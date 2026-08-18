"""
Step 7 — full-pipeline test with real data.

Real PDF generation, real PDF parsing, real gate, real PDF rendering.
LLM is StubLLM unless ANTHROPIC_API_KEY is set. The JD fetch is real HTTP
against a stable test page.
"""
import os, sys, tempfile, shutil
sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("LLM_BACKEND", "stub")

from agent.llm import get_llm
from agent.orchestrator import run_agent, AgentError

work = tempfile.mkdtemp(prefix="jobagent_e2e_")

# --- build a realistic multi-section resume PDF ---------------------------
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
resume_path = os.path.join(work, "candidate_resume.pdf")
styles = getSampleStyleSheet()
doc = SimpleDocTemplate(resume_path, pagesize=letter)
story = []
for line in [
    "Priya Sharma", "priya.sharma@email.com | +1 555 0142 | github.com/priyas",
    "", "SUMMARY",
    "Backend engineer with 4 years building data-intensive services.",
    "", "EXPERIENCE",
    "Software Engineer, DataCorp (2021-2025)",
    "Built ETL pipelines in Python processing 2M records daily",
    "Designed REST APIs with Flask and PostgreSQL",
    "Deployed services on AWS with Docker",
    "", "SKILLS",
    "Python, SQL, Flask, PostgreSQL, AWS, Docker, Git, Agile",
    "", "EDUCATION", "B.S. Computer Science, State University, 2021"]:
    story.append(Paragraph(line or "&nbsp;", styles["Normal"]))
    story.append(Spacer(1, 4))
doc.build(story)
print(f"Built test resume: {os.path.getsize(resume_path)} bytes")

events = []
def progress(stage, msg):
    events.append(stage)
    print(f"  [{stage}] {msg}")

# --- run against a real URL ----------------------------------------------
# A stable, real page with job-like text. Falls back gracefully if offline.
test_url = "https://raw.githubusercontent.com/github/docs/main/README.md"

print("\n--- Running full pipeline ---")
try:
    result = run_agent(test_url, resume_path, get_llm(), work, progress=progress)
    print("\n--- Result ---")
    print(f"  Fit score : {result['fit_score']}")
    print(f"  Role      : {result['role']}")
    print(f"  Warnings  : {result['warnings']}")
    ok = True
    for name, path in result["files"].items():
        exists = os.path.exists(path) and os.path.getsize(path) > 500
        print(f"  {name:14s}: {'OK' if exists else 'MISSING'} "
              f"({os.path.getsize(path) if os.path.exists(path) else 0} bytes)")
        ok = ok and exists
    stages_ok = events[0] == "research" and events[-1] == "done"
    print(f"\n  Pipeline order correct: {stages_ok}")
    print(f"\n{'PASS' if ok and stages_ok else 'FAIL'}: end-to-end")
    code = 0 if (ok and stages_ok) else 1
except AgentError as e:
    print(f"\nAgentError (controlled): {e}")
    code = 2
except Exception as e:
    import traceback; traceback.print_exc()
    code = 3
finally:
    # boundary: stateless — clean up
    shutil.rmtree(work, ignore_errors=True)
    print(f"Cleaned work dir: {work}")

sys.exit(code)
