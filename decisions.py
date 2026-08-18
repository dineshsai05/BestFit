"""
Step 5 — decision logic.

The agent's rule: NO WRITING until research is complete and sound.
These functions are the gate. The orchestrator calls them between stages
and refuses to proceed on failure.

  validate_role(A)      -> list of problems (empty = ok)
  validate_company(B)   -> list of problems
  validate_candidate(C) -> list of problems
  research_is_complete(A, B, C) -> (bool, reasons)
  compute_gaps(A, C)    -> fills C["gaps"]
  decide_seniority_flag(A, C) -> optional warning string
"""


def validate_role(a):
    problems = []
    if not a.get("job_title"):
        problems.append("Role: no job title extracted from the posting")
    if not a.get("company_name"):
        problems.append("Role: no company name extracted")
    if not a.get("required_skills") and not a.get("responsibilities"):
        problems.append("Role: posting had no skills or responsibilities — "
                         "scrape may have failed or page was not a job posting")
    if len(a.get("raw_jd_text", "")) < 100:
        problems.append("Role: job description text is too short to be reliable")
    return problems


def validate_company(b):
    problems = []
    if not b.get("what_they_do"):
        problems.append("Company: no description of what the company does")
    if not b.get("company_name"):
        problems.append("Company: missing company name")
    return problems


def validate_candidate(c):
    problems = []
    contact = c.get("contact") or {}
    if not contact.get("name"):
        problems.append("Candidate: no name found on the resume")
    if not c.get("experience") and not c.get("skills"):
        problems.append("Candidate: resume had no experience or skills — "
                         "parse may have failed or PDF was not a resume")
    return problems


def compute_gaps(a, c):
    """Decision: which required skills are NOT evidenced in the resume."""
    required = [s.lower().strip() for s in a.get("required_skills", [])]
    have = set(s.lower().strip() for s in c.get("skills", []))
    blob = " ".join([
        c.get("summary", ""),
        c.get("raw_resume_text", ""),
        " ".join(b for e in c.get("experience", []) for b in e.get("bullets", [])),
    ]).lower()
    gaps = [s for s in required if s and s not in have and s not in blob]
    c["gaps"] = gaps
    return gaps


def decide_seniority_flag(a, c):
    """Decision: warn if candidate experience is far from role seniority."""
    expected = {"intern": 0, "junior": 1, "mid": 3,
                "senior": 6, "lead": 9, "exec": 12}
    level = (a.get("seniority_level") or "mid").lower()
    need = expected.get(level, 3)
    have = c.get("years_experience") or 0
    if have + 2 < need:
        return (f"Candidate has ~{have} yrs experience; the role reads as "
                f"'{level}' (typically ~{need}+ yrs). Fit score will reflect this.")
    return None


def research_is_complete(a, b, c):
    """THE GATE. Returns (ok, reasons). Orchestrator must not write if not ok."""
    reasons = validate_role(a) + validate_company(b) + validate_candidate(c)
    return (len(reasons) == 0, reasons)
