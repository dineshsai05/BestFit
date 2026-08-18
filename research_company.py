"""
Tool 2 — research_company

Builds Artifact B (the Company) from the company name.

Two modes:
  - If a `search` callable is provided, it's used to gather live snippets
    which are passed to the LLM for grounded summarization.
  - If not, the LLM summarizes from its own knowledge (and `recent_news`
    will note that it is not live-verified).

Pure-function contract:
    research_company(company_name, llm, search=None) -> dict (Artifact B)

`search(query) -> list[{title, url, snippet}]` is injectable for testing.
"""


class ResearchError(Exception):
    pass


def research_company(company_name, llm, search=None):
    if not company_name or not company_name.strip():
        raise ResearchError("No company name to research")
    company_name = company_name.strip()

    snippets = []
    sources = []
    if search is not None:
        for q in (f"{company_name} company overview",
                  f"{company_name} recent news 2025 2026"):
            try:
                for hit in (search(q) or [])[:4]:
                    snippets.append(f"- {hit.get('title','')}: {hit.get('snippet','')}")
                    if hit.get("url"):
                        sources.append(hit["url"])
            except Exception:
                # search failures are non-fatal; fall back to model knowledge
                pass

    system = (
        "You research a company so a job applicant can tailor an application. "
        "Summarize factually. If you are not confident a news item is recent "
        "and real, do not include it. Never fabricate funding rounds or events."
    )
    if snippets:
        evidence = "Search results:\n" + "\n".join(snippets[:16])
    else:
        evidence = ("No live search results available. Summarize from general "
                    "knowledge and set recent_news to an empty array.")

    user = (
        f"Research the company: {company_name}\n\n{evidence}\n\n"
        "Return JSON with: what_they_do (one paragraph), industry, stage "
        "(startup/growth/public/nonprofit/unknown), tone "
        "(formal/casual/mission-driven/technical), recent_news (array of dated "
        "items, empty if none verified), sources (array of URLs)."
    )
    artifact = llm.complete(system, user, max_tokens=1200, json_mode=True)

    # attach the real source URLs we actually collected
    if sources:
        artifact["sources"] = list(dict.fromkeys(sources))
    artifact.setdefault("sources", [])
    artifact.setdefault("recent_news", [])
    artifact["company_name"] = company_name
    return artifact
