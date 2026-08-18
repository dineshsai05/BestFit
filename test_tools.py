"""
Step 4 — independent tool tests.

Each tool tested in isolation: no network, no API key. Uses StubLLM and
injected fake fetchers/searchers. Run: python3 test_tools.py
"""
import os, sys, tempfile
os.environ["LLM_BACKEND"] = "stub"
sys.path.insert(0, os.path.dirname(__file__))

from agent.llm import get_llm
from tools.scrape_jd import scrape_jd, html_to_text, ScrapeError
from tools.research_company import research_company, ResearchError
from tools.parse_resume import extract_pdf_text, parse_resume, ResumeError
from tools.writers import (compute_keyword_overlap, score_fit,
                           tailor_resume, write_cover_letter)
from tools.render_pdf import render_resume, render_fit_report

PASS, FAIL = 0, 0
def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1; print(f"  PASS  {name}")
    else:
        FAIL += 1; print(f"  FAIL  {name}  {detail}")

llm = get_llm()

FAKE_JD_HTML = """
<html><body><nav>menu</nav><main>
<h1>Senior Python Engineer</h1>
<p>Company: Acme Data</p>
<p>We are looking for a senior engineer to build data pipelines.</p>
<ul><li>Develop backend services in Python</li>
<li>Design scalable APIs with Flask</li>
<li>Lead code reviews</li></ul>
<p>Required: Python, SQL, AWS, Docker. This role is remote.</p>
</main><footer>copyright</footer></body></html>
"""

print("\n[Tool 1] scrape_jd")
art_a = scrape_jd("https://example.com/job/123", llm,
                  fetcher=lambda u: FAKE_JD_HTML)
check("returns job_title", bool(art_a.get("job_title")))
check("returns required_skills", len(art_a.get("required_skills", [])) > 0,
      str(art_a.get("required_skills")))
check("nav/footer stripped", "menu" not in html_to_text(FAKE_JD_HTML)
      and "copyright" not in html_to_text(FAKE_JD_HTML))
check("raw_jd_text present", len(art_a.get("raw_jd_text", "")) > 50)
check("source_url attached", art_a.get("source_url", "").startswith("http"))
try:
    scrape_jd("ftp://bad", llm, fetcher=lambda u: FAKE_JD_HTML)
    check("rejects non-http", False)
except ScrapeError:
    check("rejects non-http", True)
try:
    scrape_jd("https://x.com", llm, fetcher=lambda u: "<html></html>")
    check("rejects empty page", False)
except ScrapeError:
    check("rejects empty page", True)

print("\n[Tool 2] research_company")
fake_search = lambda q: [
    {"title": "Acme Data raises Series B", "url": "https://news.example/1",
     "snippet": "Acme Data, a data infra startup, raised $40M."}]
art_b = research_company("Acme Data", llm, search=fake_search)
check("returns what_they_do", bool(art_b.get("what_they_do")))
check("collects real source urls", "https://news.example/1" in art_b.get("sources", []))
check("works with no search", bool(research_company("Acme Data", llm).get("what_they_do")))
try:
    research_company("  ", llm)
    check("rejects empty name", False)
except ResearchError:
    check("rejects empty name", True)

print("\n[Tool 3] parse_resume")
# build a tiny real PDF to extract from
from reportlab.pdfgen import canvas
tmp_resume = os.path.join(tempfile.gettempdir(), "_test_resume.pdf")
c = canvas.Canvas(tmp_resume)
for i, line in enumerate([
    "Jane Doe", "jane@example.com  +1 555 0100",
    "Skills: Python, SQL, AWS, Flask, Docker",
    "- Built data pipelines in Python",
    "- Led migration to AWS"]):
    c.drawString(72, 720 - i * 18, line)
c.save()
text = extract_pdf_text(tmp_resume)
check("extracts text from PDF", "Jane Doe" in text)
art_c = parse_resume(tmp_resume, llm)
check("returns contact", isinstance(art_c.get("contact"), dict))
check("returns skills", len(art_c.get("skills", [])) > 0, str(art_c.get("skills")))
check("gaps defaulted empty", art_c.get("gaps") == [])
try:
    extract_pdf_text("/no/such/file.pdf")
    check("rejects missing file", False)
except ResumeError:
    check("rejects missing file", True)
try:
    extract_pdf_text(os.path.join(tempfile.gettempdir(), "x.txt"))
    check("rejects non-pdf", False)
except ResumeError:
    check("rejects non-pdf", True)

print("\n[Tool 4] score_fit / keyword overlap")
overlap = compute_keyword_overlap(
    {"required_skills": ["Python", "SQL", "Rust"]},
    {"skills": ["python", "sql"], "experience": [], "raw_resume_text": ""})
check("overlap matched count", overlap["match_pct"] == 67, str(overlap))
check("overlap finds missing", "rust" in overlap["missing"])
fit = score_fit(art_a, art_c, llm)
check("score in 0-100", 0 <= fit["score"] <= 100, str(fit["score"]))
check("fit has breakdown", all(k in fit for k in
      ("strengths", "gaps", "to_address", "summary")))

print("\n[Tool 5/6] writers")
resume_md = tailor_resume(art_a, art_b, art_c, llm)
check("tailored resume non-empty", len(resume_md) > 20)
letter_md = write_cover_letter(art_a, art_b, art_c, fit, llm)
check("cover letter non-empty", len(letter_md) > 20)

print("\n[Tool 7] render_pdf")
out1 = os.path.join(tempfile.gettempdir(), "_test_resume_out.pdf")
out2 = os.path.join(tempfile.gettempdir(), "_test_fit_out.pdf")
render_resume("# Jane Doe\n\n## Experience\n\n- Built **pipelines**\n- Led team",
              out1)
render_fit_report(fit, art_a, art_b, out2)
check("resume PDF created", os.path.getsize(out1) > 500)
check("fit PDF created", os.path.getsize(out2) > 500)
# markdown edge cases that previously broke renderers
render_resume("# A & B <test>\n\n- item with * star", out1)
check("renders XML-unsafe chars", os.path.getsize(out1) > 500)

print(f"\n{'='*40}\n  {PASS} passed, {FAIL} failed\n{'='*40}")
sys.exit(0 if FAIL == 0 else 1)
