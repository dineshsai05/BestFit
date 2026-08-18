"""
Tool 1 — scrape_jd

Scrapes a job posting URL, strips it to readable text, and uses the LLM layer
to extract structured Artifact A (the Role).

Pure-function contract:
    scrape_jd(url, llm, fetcher=None) -> dict (Artifact A)

`fetcher` is injectable so the tool can be tested independently with fake HTML
(no network). In production it defaults to a real HTTP GET.
"""
import re
from urllib.parse import urlparse
from bs4 import BeautifulSoup


class ScrapeError(Exception):
    pass


def _default_fetcher(url, timeout=15):
    import requests
    headers = {"User-Agent": "Mozilla/5.0 (compatible; JobAgent/1.0)"}
    resp = requests.get(url, headers=headers, timeout=timeout)
    resp.raise_for_status()
    return resp.text


def _validate_url(url):
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        raise ScrapeError(f"URL must be http/https, got: {p.scheme or 'none'}")
    if not p.netloc:
        raise ScrapeError("URL has no domain")


def html_to_text(html):
    """Strip a page to readable text. Drops nav/script/style/footer noise."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "svg"]):
        tag.decompose()
    # job boards often put the JD in <main> or a role=main container
    main = soup.find("main") or soup.find(attrs={"role": "main"}) or soup.body or soup
    text = main.get_text(separator="\n")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    # collapse runaway whitespace
    return "\n".join(lines)


def scrape_jd(url, llm, fetcher=None):
    _validate_url(url)
    fetcher = fetcher or _default_fetcher

    try:
        html = fetcher(url)
    except Exception as e:
        raise ScrapeError(f"Could not fetch URL: {e}") from e

    text = html_to_text(html)
    if len(text) < 120:
        raise ScrapeError(
            "Page had almost no readable text — it may be JavaScript-rendered "
            "or behind a login. Try pasting the JD text directly."
        )

    system = (
        "You extract structured data from a job posting. Given the raw text of "
        "a job description page, extract the job description fields. Do not "
        "invent requirements that are not present."
    )
    user = (
        f"Job posting URL: {url}\n\n"
        f"Raw page text:\n{text[:12000]}\n\n"
        "Extract these fields as JSON: job_title, company_name, location, "
        "responsibilities (array), required_skills (array), preferred_skills "
        "(array), seniority_level (one of intern/junior/mid/senior/lead/exec), "
        "keywords (array of important JD vocabulary), raw_jd_text (the cleaned "
        "JD text, max 4000 chars)."
    )
    artifact = llm.complete(system, user, max_tokens=2000, json_mode=True)

    # guarantee the cleaned text is present for downstream grounding
    artifact.setdefault("raw_jd_text", text[:4000])
    if not artifact.get("raw_jd_text"):
        artifact["raw_jd_text"] = text[:4000]
    artifact["source_url"] = url
    return artifact
