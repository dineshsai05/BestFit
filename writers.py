"""
Tools 4, 5, 6 — the writing stage.

These run ONLY after research artifacts A, B, C exist and validate.

  score_fit(role, candidate, llm)            -> dict (score + breakdown)
  tailor_resume(role, company, candidate, llm) -> str (markdown)
  write_cover_letter(role, company, candidate, fit, llm) -> str (markdown)

`compute_keyword_overlap` is a deterministic helper, separately testable,
that gives the LLM a factual anchor for the score.
"""


def compute_keyword_overlap(role, candidate):
    """Deterministic: which required skills are evidenced in the resume."""
    required = [s.lower().strip() for s in role.get("required_skills", [])]
    haystack = " ".join([
        " ".join(candidate.get("skills", [])),
        candidate.get("summary", ""),
        " ".join(b for exp in candidate.get("experience", [])
                 for b in exp.get("bullets", [])),
        candidate.get("raw_resume_text", ""),
    ]).lower()

    matched = [s for s in required if s and s in haystack]
    missing = [s for s in required if s and s not in haystack]
    pct = round(100 * len(matched) / len(required)) if required else 0
    return {"matched": matched, "missing": missing, "match_pct": pct}


def score_fit(role, candidate, llm):
    overlap = compute_keyword_overlap(role, candidate)
    system = (
        "You produce a fit score for a job applicant. Be honest and specific. "
        "Use the provided keyword overlap as a factual anchor but also weigh "
        "seniority and experience relevance. Do not inflate the score."
    )
    user = (
        "Score the fit between this candidate and role.\n\n"
        f"ROLE: {role.get('job_title')} (seniority: {role.get('seniority_level')})\n"
        f"Required skills: {role.get('required_skills')}\n"
        f"Preferred skills: {role.get('preferred_skills')}\n\n"
        f"CANDIDATE: ~{candidate.get('years_experience')} yrs experience\n"
        f"Skills: {candidate.get('skills')}\n"
        f"Experience: {[e.get('title') for e in candidate.get('experience', [])]}\n\n"
        f"Keyword overlap (factual anchor): {overlap['match_pct']}% of required "
        f"skills evidenced. Matched: {overlap['matched']}. Missing: {overlap['missing']}.\n\n"
        "Return JSON: score (integer 0-100), strengths (array), gaps (array), "
        "to_address (array of concrete actions), summary (plain-English paragraph)."
    )
    result = llm.complete(system, user, max_tokens=1200, json_mode=True)
    result["_keyword_overlap"] = overlap
    # clamp score to a sane range
    try:
        result["score"] = max(0, min(100, int(result.get("score", 0))))
    except (ValueError, TypeError):
        result["score"] = overlap["match_pct"]
    return result


def tailor_resume(role, company, candidate, llm):
    system = (
        "You rewrite a resume to match a specific job. STRICT RULE: you may "
        "re-word, re-order, and re-prioritize the candidate's real experience "
        "to mirror the job description's language — but you may NOT invent any "
        "job, skill, metric, or credential the candidate does not have. "
        "Output clean markdown."
    )
    user = (
        f"Rewrite the resume below to target this role. Mirror the JD keywords "
        f"where they truthfully apply.\n\n"
        f"TARGET ROLE: {role.get('job_title')} at {company.get('company_name')}\n"
        f"JD keywords to mirror: {role.get('keywords')}\n"
        f"Responsibilities: {role.get('responsibilities')}\n\n"
        f"CANDIDATE CONTACT: {candidate.get('contact')}\n"
        f"CURRENT SUMMARY: {candidate.get('summary')}\n"
        f"EXPERIENCE: {candidate.get('experience')}\n"
        f"SKILLS: {candidate.get('skills')}\n"
        f"EDUCATION: {candidate.get('education')}\n\n"
        "Return JSON with one field: markdown (the full tailored resume in "
        "markdown — contact header, summary, experience with bullets, skills, "
        "education)."
    )
    result = llm.complete(system, user, max_tokens=3000, json_mode=True)
    return result.get("markdown", "").strip()


def write_cover_letter(role, company, candidate, fit, llm):
    system = (
        "You write a concise, specific cover letter (250-350 words). Reference "
        "concrete facts about the company and role. Use only real experience "
        "from the candidate's resume. No generic filler. Match the company's tone."
    )
    user = (
        f"Write a cover letter.\n\n"
        f"ROLE: {role.get('job_title')} at {company.get('company_name')}\n"
        f"COMPANY does: {company.get('what_they_do')}\n"
        f"COMPANY tone: {company.get('tone')}\n"
        f"RECENT NEWS: {company.get('recent_news')}\n"
        f"WHY THEY FIT (strengths): {fit.get('strengths')}\n\n"
        f"CANDIDATE: {candidate.get('contact', {}).get('name')}\n"
        f"EXPERIENCE: {candidate.get('experience')}\n"
        f"SKILLS: {candidate.get('skills')}\n\n"
        "Return JSON with one field: markdown (the full letter, with greeting "
        "and sign-off)."
    )
    result = llm.complete(system, user, max_tokens=1500, json_mode=True)
    return result.get("markdown", "").strip()
