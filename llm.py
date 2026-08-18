"""
Pluggable LLM layer.

The agent never calls an LLM SDK directly. It calls `get_llm()` which returns
an object with one method: `.complete(system, user, max_tokens, json_mode)`.

Two backends:
  - AnthropicLLM : real reasoning via the Anthropic API (set ANTHROPIC_API_KEY)
  - StubLLM      : deterministic, offline. Used for independent tool tests so
                   tests don't depend on a network or an API key.

Selection: env var LLM_BACKEND = "anthropic" | "stub" (default: auto-detect).
"""
import os
import json
import re


class LLMError(Exception):
    pass


class AnthropicLLM:
    """Real backend. Imports the SDK lazily so the stub path needs no install."""
    def __init__(self, model="claude-sonnet-4-20250514"):
        self.model = model
        self._client = None

    def _client_lazy(self):
        if self._client is None:
            try:
                import anthropic
            except ImportError as e:
                raise LLMError("anthropic SDK not installed") from e
            key = os.environ.get("ANTHROPIC_API_KEY")
            if not key:
                raise LLMError("ANTHROPIC_API_KEY not set")
            self._client = anthropic.Anthropic(api_key=key)
        return self._client

    def complete(self, system, user, max_tokens=2000, json_mode=False):
        client = self._client_lazy()
        if json_mode:
            system = system + "\n\nRespond with ONLY valid JSON. No prose, no markdown fences."
        resp = client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        return _parse_json(text) if json_mode else text


class StubLLM:
    """
    Offline backend. Returns deterministic, schema-correct output so every
    tool can be tested independently (Step 4) without a network.
    It does light keyword work so the output reflects the real input.
    """
    def complete(self, system, user, max_tokens=2000, json_mode=False):
        task = _detect_task(system + " " + user)

        if task == "parse_jd":
            return {
                "job_title": _grab(user, r"(?:title|role)[:\-]\s*(.+)") or "Software Engineer",
                "company_name": _grab(user, r"(?:company|at)[:\-]\s*(.+)") or "Unknown Co",
                "location": "Remote" if "remote" in user.lower() else "Unspecified",
                "responsibilities": _lines_with(user, ["build", "develop", "lead", "design", "own"])[:5]
                                    or ["Responsibilities not clearly listed"],
                "required_skills": _skills(user),
                "preferred_skills": [],
                "seniority_level": _seniority(user),
                "keywords": _skills(user)[:10],
                "raw_jd_text": user[:4000],
            }
        if task == "research_company":
            name = _grab(user, r"company[:\-]\s*(.+)") or "the company"
            return {
                "what_they_do": f"{name} operates in its stated industry. "
                                "(stub: company research summary)",
                "industry": "Technology",
                "stage": "unknown",
                "tone": "professional",
                "recent_news": ["(stub) No live news fetched in offline mode"],
                "sources": [],
            }
        if task == "parse_resume":
            return {
                "contact": {
                    "name": _grab(user, r"(?m)^([A-Z][a-z]+ [A-Z][a-z]+)\s*$") or "Candidate Name",
                    "email": _grab(user, r"([\w.]+@[\w.]+)") or "",
                    "phone": _grab(user, r"(\+?[\d ()\-]{7,})") or "",
                    "links": re.findall(r"https?://[^\s]+", user)[:4],
                },
                "summary": "",
                "experience": [{"title": "Experience", "org": "(stub parse)",
                                "dates": "", "bullets": _lines_with(user, ["-", "•"])[:6]}],
                "skills": _skills(user),
                "education": [],
                "years_experience": 3,
                "gaps": [],
            }
        if task == "score_fit":
            return {
                "score": 72,
                "strengths": ["Relevant core skills present in resume"],
                "gaps": ["Some preferred skills not evidenced"],
                "to_address": ["Add metrics to experience bullets"],
                "summary": "(stub) Solid baseline fit; address listed gaps.",
            }
        if task == "write_resume":
            return {"markdown": "# Tailored Resume\n\n(stub) Resume tailored to JD keywords."}
        if task == "write_letter":
            return {"markdown": "Dear Hiring Manager,\n\n(stub) Cover letter body.\n\nSincerely,\nCandidate"}

        return {} if json_mode else "(stub) no task matched"


# ---- helpers --------------------------------------------------------------

def _detect_task(blob):
    b = blob.lower()
    # order matters: most specific first
    if "cover letter" in b:                              return "write_letter"
    if "rewrite the resume" in b or "tailored resume" in b: return "write_resume"
    if "fit score" in b or "score the fit" in b:         return "score_fit"
    if "parse this resume" in b or ("parse" in b and "resume" in b): return "parse_resume"
    if "research the company" in b or ("research" in b and "company" in b): return "research_company"
    if "extract" in b and "job" in b:                    return "parse_jd"
    return "unknown"


_SKILL_VOCAB = ["python", "javascript", "react", "sql", "aws", "docker",
                "kubernetes", "java", "go", "rust", "typescript", "node",
                "machine learning", "nlp", "flask", "django", "postgres",
                "leadership", "communication", "agile", "ci/cd", "git"]


def _skills(text):
    t = text.lower()
    return [s for s in _SKILL_VOCAB if s in t]


def _seniority(text):
    t = text.lower()
    for level in ["intern", "junior", "senior", "lead", "principal", "staff", "director"]:
        if level in t:
            return level
    return "mid"


def _grab(text, pattern):
    m = re.search(pattern, text, re.IGNORECASE)
    return m.group(1).strip() if m else None


def _lines_with(text, needles):
    out = []
    for line in text.splitlines():
        ls = line.strip().lower()
        if any(n in ls for n in needles) and len(line.strip()) > 3:
            out.append(line.strip().lstrip("-•").strip())
    return out


def _lines_starting(text, needles):
    return _lines_with(text, needles)


def _parse_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            return json.loads(m.group(0))
        raise LLMError(f"LLM did not return valid JSON: {text[:200]}")


def get_llm():
    backend = os.environ.get("LLM_BACKEND", "").lower()
    if backend == "stub":
        return StubLLM()
    if backend == "anthropic":
        return AnthropicLLM()
    # auto: real if a key exists, else stub
    return AnthropicLLM() if os.environ.get("ANTHROPIC_API_KEY") else StubLLM()
