# Job Application Agent

Paste a job URL, upload a resume, hit run — get back a tailored resume,
cover letter, and an honest fit score as three PDFs.

## What it does

```
RESEARCH                 GATE              WRITE                 RENDER
scrape JD ───┐                       ┌─ score fit ──┐
research co ─┼─► all 3 valid? ──yes─►├─ tailor CV ──┼─► 3 PDFs
parse resume ┘        │              └─ cover ltr ──┘
                      no
                      └─► refuse: "research incomplete"
```

Writing is **blocked in code** until all three research artifacts exist and
pass validation. The agent never writes from a partial picture.

## Boundaries (enforced)

- Does not submit applications anywhere
- Does not search for jobs
- Stores nothing — results live in a temp dir, swept after 30 min
- Does not invent candidate experience — only re-words real resume content

## How it was built (10 steps)

1. **Goal in specific terms** — `SPEC.md`
2. **Every piece of info needed** — the three artifacts in `SPEC.md`
3. **Functions + tools** — `tools/` (scrape, research, parse, write, render)
4. **Test tools independently** — `test_tools.py` (26 tests, stubbed LLM)
5. **Decision logic** — `agent/decisions.py` (the validation gate)
6. **Orchestration layer** — `agent/orchestrator.py`
7. **Test with real data** — `test_e2e.py` (real HTTP + PDF I/O)
8. **Guardrails** — `agent/guardrails.py` `check_output`, SSRF block
9. **Rate limits** — `agent/guardrails.py` `RateLimiter`
10. **Validation** — `agent/guardrails.py` `validate_inputs`

## Pluggable LLM

`agent/llm.py` exposes `get_llm()`. Two backends:

- `AnthropicLLM` — real reasoning. Set `ANTHROPIC_API_KEY`.
- `StubLLM` — deterministic, offline. Used by all tests.

Select with `LLM_BACKEND=anthropic|stub`, or let it auto-detect (real if a
key is present, stub otherwise).

## Run

```bash
pip install reportlab pdfplumber requests beautifulsoup4 flask
export ANTHROPIC_API_KEY=sk-...      # optional; omit to run in stub mode
python3 app.py                       # http://localhost:5000
```

## Test

```bash
python3 test_tools.py        # 26 — each tool in isolation
python3 test_e2e.py          # full pipeline, real data
python3 test_guardrails.py   # 19 — guardrails + web layer
```

## Layout

```
job_agent/
  app.py                  Flask UI + endpoints
  agent/
    __init__.py           apply() — public entry point
    llm.py                pluggable LLM layer
    orchestrator.py       runs the pipeline, enforces the gate
    decisions.py          validation gate + gap/seniority logic
    guardrails.py         input validation, rate limit, output check
  tools/
    scrape_jd.py          Tool 1 — JD scrape + extract  (Artifact A)
    research_company.py   Tool 2 — company research     (Artifact B)
    parse_resume.py       Tool 3 — resume parse         (Artifact C)
    writers.py            Tools 4-6 — score, tailor, cover letter
    render_pdf.py         Tool 7 — markdown -> PDF
  SPEC.md                 Steps 1-2: goal + information contract
  test_*.py               the test suite
```

## Notes / known limits

- Scraping JS-rendered job boards (some Workday/Greenhouse setups) may
  return thin text; the scraper raises a clear error telling the user to
  paste the JD instead. A headless-browser fetcher could be slotted into
  `scrape_jd`'s injectable `fetcher` argument.
- Company research is "best effort": pass a `search` backend for live
  results, otherwise the LLM summarizes from its own knowledge and
  `recent_news` is left empty rather than guessed.
- Rate limits are in-memory (reset on restart) — fine for a single
  instance; use a shared store for multi-instance deploys.
