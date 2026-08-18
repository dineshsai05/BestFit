"""
Step 6 — orchestration layer.

run_agent() executes the full pipeline in the order the spec demands:

    RESEARCH  (scrape JD, research company, parse resume)
       |
    GATE      (research_is_complete — writing is blocked if this fails)
       |
    WRITE     (score fit, tailor resume, write cover letter)
       |
    RENDER    (three PDFs)

It is stateless: everything lives under a caller-supplied work_dir, and the
caller is responsible for deleting it (the boundary: "doesn't store anything").

`progress` is an optional callback(stage:str, msg:str) so the UI can stream
status. `search` is the optional live-search backend for company research.
"""
import os
from tools.scrape_jd import scrape_jd, ScrapeError
from tools.research_company import research_company, ResearchError
from tools.parse_resume import parse_resume, ResumeError
from tools.writers import score_fit, tailor_resume, write_cover_letter
from tools.render_pdf import render_resume, render_cover_letter, render_fit_report
from agent.decisions import (research_is_complete, compute_gaps,
                             decide_seniority_flag)


class AgentError(Exception):
    """Raised for a controlled, user-facing failure."""


def _noop(stage, msg):
    pass


def run_agent(job_url, resume_path, llm, work_dir,
              progress=None, search=None):
    progress = progress or _noop
    os.makedirs(work_dir, exist_ok=True)
    warnings = []

    # ---- RESEARCH ---------------------------------------------------------
    progress("research", "Scraping the job posting...")
    try:
        role = scrape_jd(job_url, llm, fetcher=None)
    except ScrapeError as e:
        raise AgentError(f"Could not read the job posting. {e}") from e

    progress("research", f"Researching {role.get('company_name', 'the company')}...")
    try:
        company = research_company(role.get("company_name", ""), llm, search=search)
    except ResearchError:
        # company research is the least critical artifact — degrade, don't die
        company = {"company_name": role.get("company_name", "the company"),
                   "what_they_do": "Company research unavailable.",
                   "industry": "unknown", "stage": "unknown",
                   "tone": "professional", "recent_news": [], "sources": []}
        warnings.append("Company research was limited; cover letter will be "
                         "less company-specific.")

    progress("research", "Reading the resume...")
    try:
        candidate = parse_resume(resume_path, llm)
    except ResumeError as e:
        raise AgentError(f"Could not read the resume. {e}") from e

    # ---- GATE -------------------------------------------------------------
    progress("validate", "Checking research is complete...")
    ok, reasons = research_is_complete(role, company, candidate)
    if not ok:
        raise AgentError("Research incomplete — cannot write the application:\n  - "
                         + "\n  - ".join(reasons))

    # decision logic that informs the writing
    compute_gaps(role, candidate)
    flag = decide_seniority_flag(role, candidate)
    if flag:
        warnings.append(flag)

    # ---- WRITE ------------------------------------------------------------
    progress("write", "Scoring fit...")
    fit = score_fit(role, candidate, llm)

    progress("write", "Tailoring the resume...")
    resume_md = tailor_resume(role, company, candidate, llm)
    if not resume_md:
        raise AgentError("Resume tailoring produced no output.")

    progress("write", "Writing the cover letter...")
    letter_md = write_cover_letter(role, company, candidate, fit, llm)
    if not letter_md:
        raise AgentError("Cover letter writing produced no output.")

    # ---- RENDER -----------------------------------------------------------
    progress("render", "Rendering PDFs...")
    out = {
        "resume": os.path.join(work_dir, "tailored_resume.pdf"),
        "cover_letter": os.path.join(work_dir, "cover_letter.pdf"),
        "fit_report": os.path.join(work_dir, "fit_report.pdf"),
    }
    render_resume(resume_md, out["resume"])
    render_cover_letter(letter_md, out["cover_letter"])
    render_fit_report(fit, role, company, out["fit_report"])

    progress("done", "Application package ready.")
    return {
        "files": out,
        "fit_score": fit.get("score"),
        "fit_summary": fit.get("summary"),
        "warnings": warnings,
        "role": {"title": role.get("job_title"),
                 "company": company.get("company_name")},
    }
