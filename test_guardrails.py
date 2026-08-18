"""Tests for Steps 8-10 (guardrails) and the web layer."""
import os, sys, tempfile, io
os.environ["LLM_BACKEND"] = "stub"
sys.path.insert(0, os.path.dirname(__file__))

from agent.guardrails import (validate_job_url, validate_resume_file,
                              RateLimiter, check_output, GuardrailError)

PASS = FAIL = 0
def check(name, cond, detail=""):
    global PASS, FAIL
    if cond: PASS += 1; print(f"  PASS  {name}")
    else: FAIL += 1; print(f"  FAIL  {name}  {detail}")

def expect_block(name, fn):
    try:
        fn(); check(name, False, "was NOT blocked")
    except GuardrailError:
        check(name, True)

# build a valid + invalid PDF
from reportlab.pdfgen import canvas
good_pdf = os.path.join(tempfile.gettempdir(), "_g_good.pdf")
canvas.Canvas(good_pdf).save()
fake_pdf = os.path.join(tempfile.gettempdir(), "_g_fake.pdf")
open(fake_pdf, "wb").write(b"this is not a pdf")
empty_pdf = os.path.join(tempfile.gettempdir(), "_g_empty.pdf")
open(empty_pdf, "wb").close()

print("\n[Step 10] input validation")
check("accepts good URL", validate_job_url("https://example.com/job"))
expect_block("blocks empty URL", lambda: validate_job_url(""))
expect_block("blocks non-http", lambda: validate_job_url("ftp://x.com"))
expect_block("blocks no-domain", lambda: validate_job_url("https://"))
expect_block("blocks localhost (SSRF)", lambda: validate_job_url("http://localhost/x"))
expect_block("blocks 127.0.0.1 (SSRF)", lambda: validate_job_url("http://127.0.0.1/x"))
check("accepts valid PDF", validate_resume_file(good_pdf))
expect_block("blocks missing file", lambda: validate_resume_file("/no/file.pdf"))
expect_block("blocks non-PDF content", lambda: validate_resume_file(fake_pdf))
expect_block("blocks empty file", lambda: validate_resume_file(empty_pdf))

print("\n[Step 9] rate limiting")
rl = RateLimiter(max_requests=3, window_seconds=3600)
for i in range(3):
    rl.check("clientA")
check("allows up to limit", rl.remaining("clientA") == 0)
expect_block("blocks over limit", lambda: rl.check("clientA"))
rl.check("clientB")  # different client unaffected
check("isolates clients", rl.remaining("clientB") == 2)

print("\n[Step 8] output guardrail")
expect_block("blocks missing files",
             lambda: check_output({"files": {}, "fit_score": 70}))
expect_block("blocks bad score",
             lambda: check_output({"files": {"resume": good_pdf,
                "cover_letter": good_pdf, "fit_report": good_pdf},
                "fit_score": 250}))

print("\n[web] Flask layer")
import app as webapp
client = webapp.app.test_client()
r = client.get("/")
check("serves UI", r.status_code == 200 and b"Application" in r.data)
# missing resume
r = client.post("/apply", data={"job_url": "https://example.com"})
check("rejects no resume", r.status_code == 400)
# bad url with a resume
with open(good_pdf, "rb") as f:
    r = client.post("/apply", data={
        "job_url": "ftp://bad", "resume": (io.BytesIO(f.read()), "r.pdf")},
        content_type="multipart/form-data")
check("rejects bad url via web", r.status_code == 400, str(r.status_code))
# expired download token
r = client.get("/download/nosuchtoken/resume")
check("404 on bad token", r.status_code == 404)

print(f"\n{'='*40}\n  {PASS} passed, {FAIL} failed\n{'='*40}")
sys.exit(0 if FAIL == 0 else 1)
