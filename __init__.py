"""
Public entry point for the job application agent.

apply(job_url, resume_path, client_id, ...) is the single function the web
layer calls. It enforces, in order:

    rate limit  ->  input validation  ->  orchestration  ->  output check

and guarantees the work directory is cleaned up (stateless boundary).
"""
import os
import shutil
import tempfile

from agent.llm import get_llm
from agent.orchestrator import run_agent, AgentError
from agent.guardrails import (validate_inputs, check_output,
                              RateLimiter, GuardrailError)

# one shared limiter for the process
_LIMITER = RateLimiter(max_requests=5, window_seconds=3600)


def apply(job_url, resume_path, client_id="anon",
          progress=None, search=None, keep_files=True):
    """
    Returns a result dict (see orchestrator.run_agent) on success.
    Raises GuardrailError or AgentError with a user-safe message on failure.

    The caller owns result['files'] paths and must delete the parent dir
    when the user has downloaded them.
    """
    # Step 9: rate limit first — cheapest rejection
    _LIMITER.check(client_id)

    # Step 10: validate inputs before any network/LLM work
    job_url, resume_path = validate_inputs(job_url, resume_path)

    work_dir = tempfile.mkdtemp(prefix="jobagent_")
    try:
        result = run_agent(job_url, resume_path, get_llm(), work_dir,
                           progress=progress, search=search)
        # Step 8: output guardrail
        check_output(result)
        result["work_dir"] = work_dir
        return result
    except (AgentError, GuardrailError):
        shutil.rmtree(work_dir, ignore_errors=True)
        raise
    except Exception as e:
        shutil.rmtree(work_dir, ignore_errors=True)
        # never leak an uncontrolled stack trace to the user
        raise AgentError(f"Unexpected failure while building the application. "
                         f"({type(e).__name__})") from e


def rate_limit_remaining(client_id="anon"):
    return _LIMITER.remaining(client_id)
