"""
Steps 8, 9, 10 — guardrails, rate limits, input validation.

These wrap the orchestrator. Built from what the failure-mode probing showed:
bad URLs, missing/oversized/non-PDF resumes, abusive request rates, and
private/internal URLs (SSRF risk).

  validate_inputs(job_url, resume_path)  -> raises GuardrailError on bad input
  RateLimiter                            -> per-client request throttling
  check_output(result)                   -> sanity-checks the package before return
"""
import os
import re
import time
import socket
import ipaddress
from urllib.parse import urlparse


class GuardrailError(Exception):
    """User-facing rejection from a guardrail. Safe to show verbatim."""


# ---- Step 10: input validation -------------------------------------------

MAX_RESUME_BYTES = 5 * 1024 * 1024          # 5 MB
MAX_URL_LEN = 2000
_URL_RE = re.compile(r"^https?://", re.IGNORECASE)


def _resolves_to_private_ip(hostname):
    """SSRF guard: refuse URLs that point at internal/loopback addresses."""
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        return False  # unresolvable; the fetch will fail cleanly elsewhere
    for info in infos:
        ip = info[4][0]
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if (addr.is_private or addr.is_loopback or addr.is_link_local
                or addr.is_reserved or addr.is_multicast):
            return True
    return False


def validate_job_url(job_url):
    if not job_url or not job_url.strip():
        raise GuardrailError("Please provide a job posting URL.")
    job_url = job_url.strip()
    if len(job_url) > MAX_URL_LEN:
        raise GuardrailError("That URL is too long to be valid.")
    if not _URL_RE.match(job_url):
        raise GuardrailError("The job URL must start with http:// or https://")
    parsed = urlparse(job_url)
    if not parsed.netloc:
        raise GuardrailError("That job URL has no domain.")
    if _resolves_to_private_ip(parsed.hostname or ""):
        raise GuardrailError("That URL points to a private/internal address "
                             "and cannot be fetched.")
    return job_url


def validate_resume_file(resume_path):
    if not resume_path or not os.path.exists(resume_path):
        raise GuardrailError("Please upload a resume file.")
    if not resume_path.lower().endswith(".pdf"):
        raise GuardrailError("The resume must be a PDF file.")
    size = os.path.getsize(resume_path)
    if size == 0:
        raise GuardrailError("The uploaded resume is empty.")
    if size > MAX_RESUME_BYTES:
        raise GuardrailError(
            f"The resume is too large ({size // 1024 // 1024} MB). "
            f"Maximum is {MAX_RESUME_BYTES // 1024 // 1024} MB.")
    # confirm it's actually a PDF, not a renamed file
    with open(resume_path, "rb") as f:
        if f.read(5) != b"%PDF-":
            raise GuardrailError("That file is not a valid PDF.")
    return resume_path


def validate_inputs(job_url, resume_path):
    """Step 10 gate — run before anything touches the network or the LLM."""
    return validate_job_url(job_url), validate_resume_file(resume_path)


# ---- Step 9: rate limiting -----------------------------------------------

class RateLimiter:
    """
    Sliding-window limiter. In-memory (matches the stateless boundary — limits
    reset on restart). Keyed per client (e.g. IP or session id).
    """
    def __init__(self, max_requests=5, window_seconds=3600):
        self.max = max_requests
        self.window = window_seconds
        self._hits = {}   # client_id -> [timestamps]

    def check(self, client_id):
        now = time.time()
        hits = [t for t in self._hits.get(client_id, []) if now - t < self.window]
        if len(hits) >= self.max:
            wait = int(self.window - (now - hits[0]))
            raise GuardrailError(
                f"Rate limit reached ({self.max} applications per "
                f"{self.window // 60} min). Try again in ~{wait // 60 + 1} min.")
        hits.append(now)
        self._hits[client_id] = hits

    def remaining(self, client_id):
        now = time.time()
        hits = [t for t in self._hits.get(client_id, []) if now - t < self.window]
        return max(0, self.max - len(hits))


# ---- Step 8: output guardrails -------------------------------------------

def check_output(result):
    """
    Post-generation sanity check. Catches a pipeline that 'succeeded' but
    produced something unusable, before it reaches the user.
    """
    problems = []
    files = result.get("files", {})
    for name in ("resume", "cover_letter", "fit_report"):
        path = files.get(name)
        if not path or not os.path.exists(path):
            problems.append(f"{name} PDF was not produced")
        elif os.path.getsize(path) < 400:
            problems.append(f"{name} PDF is suspiciously small / likely empty")
    score = result.get("fit_score")
    if score is None or not (0 <= score <= 100):
        problems.append(f"fit score is out of range: {score}")
    if problems:
        raise GuardrailError("Output check failed: " + "; ".join(problems))
    return True
