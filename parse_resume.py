"""
Tool 3 — parse_resume

Extracts text from the uploaded resume PDF and builds Artifact C (the Candidate).

Pure-function contract:
    parse_resume(pdf_path, llm) -> dict (Artifact C)
    extract_pdf_text(pdf_path) -> str   (separately testable, no LLM)
"""
import os
import pdfplumber


class ResumeError(Exception):
    pass


def extract_pdf_text(pdf_path):
    """Text-extraction only. Separated so it can be tested without the LLM."""
    if not os.path.exists(pdf_path):
        raise ResumeError(f"Resume file not found: {pdf_path}")
    if not pdf_path.lower().endswith(".pdf"):
        raise ResumeError("Resume must be a PDF file")

    chunks = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            if len(pdf.pages) == 0:
                raise ResumeError("Resume PDF has no pages")
            if len(pdf.pages) > 10:
                raise ResumeError("Resume is unusually long (>10 pages) — is this a resume?")
            for page in pdf.pages:
                chunks.append(page.extract_text() or "")
    except ResumeError:
        raise
    except Exception as e:
        raise ResumeError(f"Could not read PDF: {e}") from e

    text = "\n".join(chunks).strip()
    if len(text) < 80:
        raise ResumeError(
            "Almost no text extracted — the resume may be a scanned image. "
            "OCR is not enabled; please upload a text-based PDF."
        )
    return text


def parse_resume(pdf_path, llm):
    text = extract_pdf_text(pdf_path)

    system = (
        "You parse a candidate's resume into structured data. Extract only what "
        "is actually written. Do not invent jobs, skills, or dates. If a field "
        "is absent, use an empty value."
    )
    user = (
        f"Parse this resume into JSON.\n\nResume text:\n{text[:12000]}\n\n"
        "Fields: contact (object: name, email, phone, links array), summary, "
        "experience (array of objects: title, org, dates, bullets array), "
        "skills (array), education (array), years_experience (integer estimate). "
        "Set gaps to an empty array — it is filled in later."
    )
    artifact = llm.complete(system, user, max_tokens=2500, json_mode=True)
    artifact.setdefault("gaps", [])
    artifact["raw_resume_text"] = text[:6000]
    return artifact
