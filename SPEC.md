# Job Application Agent — Spec

## Step 1: The goal, in specific terms

**Input:** exactly two things from the user
- one job posting URL (string, http/https)
- one resume file (PDF, uploaded)

**Output:** one application package
- `tailored_resume.pdf` — the candidate's resume rewritten to match the JD
- `cover_letter.pdf` — a cover letter referencing specific company + role facts
- `fit_report.pdf` — a fit score (0–100) with a plain-English breakdown:
  strengths, gaps, and concrete things to address

**Success = all three documents produced, grounded in the three research
artifacts below, with no invented facts about the candidate.**

### Hard boundaries (what it must NOT do)
- Does not submit the application anywhere
- Does not search for or suggest other jobs
- Does not persist anything between runs (stateless; temp files only)
- Does not invent experience the candidate doesn't have. The tailored resume
  may re-word and re-prioritize real content; it may not fabricate it.

## Step 2: Every piece of information the agent needs

Before any writing happens, the agent must hold THREE research artifacts.
Writing is blocked until all three exist and validate.

### Artifact A — The Role (from the job URL)
- job_title
- company_name
- location / remote status
- responsibilities[]      (what the person will do)
- required_skills[]       (must-haves)
- preferred_skills[]      (nice-to-haves)
- seniority_level         (intern/junior/mid/senior/lead/exec — inferred)
- keywords[]              (JD vocabulary to mirror in the resume)
- raw_jd_text             (kept for grounding/verification)

### Artifact B — The Company (from web research)
- what_they_do            (one-paragraph description)
- industry
- stage                   (startup / growth / public / nonprofit / unknown)
- tone                    (formal / casual / mission-driven / technical — inferred)
- recent_news[]           (1–4 recent, dated items)
- sources[]               (URLs the above came from)

### Artifact C — The Candidate (from the resume)
- contact { name, email, phone, links[] }
- summary                 (their current positioning, if present)
- experience[]            { title, org, dates, bullets[] }
- skills[]
- education[]
- years_experience        (estimated)
- gaps[]                  (required_skills from A not evidenced in the resume)

## Pipeline (later steps reference this)
research(A, B, C)  ->  validate(A, B, C)  ->  score(fit)  ->  write(resume, letter)
                                                          ->  render(3 PDFs)
