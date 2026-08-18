"""
Flask web app — the UI layer.

Endpoints:
  GET  /            -> the single-page UI
  POST /apply       -> accepts job_url + resume file, runs the agent,
                       returns JSON with download tokens + fit summary
  GET  /download/<token>/<which> -> serves one of the three result PDFs

Stateless boundary: results live in a temp dir, tracked only in memory,
and are swept after a short TTL.
"""
import os
import time
import uuid
import shutil
import threading

from flask import Flask, request, jsonify, send_file, Response

from agent import apply, rate_limit_remaining
from agent.orchestrator import AgentError
from agent.guardrails import GuardrailError

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 6 * 1024 * 1024  # 6 MB upload ceiling

# token -> {dir, files, created}
_RESULTS = {}
_RESULTS_TTL = 1800  # 30 min
_LOCK = threading.Lock()


def _sweep():
    """Delete expired result dirs — enforces the 'stores nothing' boundary."""
    now = time.time()
    with _LOCK:
        for token in list(_RESULTS):
            if now - _RESULTS[token]["created"] > _RESULTS_TTL:
                shutil.rmtree(_RESULTS[token]["dir"], ignore_errors=True)
                del _RESULTS[token]


def _client_id():
    return request.headers.get("X-Forwarded-For", request.remote_addr or "anon")


@app.route("/")
def index():
    return Response(INDEX_HTML, mimetype="text/html")


@app.route("/apply", methods=["POST"])
def do_apply():
    _sweep()
    job_url = (request.form.get("job_url") or "").strip()
    upload = request.files.get("resume")

    if not upload or not upload.filename:
        return jsonify({"error": "Please upload a resume PDF."}), 400

    tmp_dir = None
    try:
        # stage the upload to disk
        tmp_dir = os.path.join("/tmp", "upload_" + uuid.uuid4().hex)
        os.makedirs(tmp_dir, exist_ok=True)
        resume_path = os.path.join(tmp_dir, "resume.pdf")
        upload.save(resume_path)

        result = apply(job_url, resume_path, client_id=_client_id())

        token = uuid.uuid4().hex
        with _LOCK:
            _RESULTS[token] = {
                "dir": result["work_dir"],
                "files": result["files"],
                "created": time.time(),
            }
        return jsonify({
            "token": token,
            "fit_score": result["fit_score"],
            "fit_summary": result["fit_summary"],
            "warnings": result["warnings"],
            "role": result["role"],
            "downloads": {k: f"/download/{token}/{k}"
                          for k in result["files"]},
            "rate_remaining": rate_limit_remaining(_client_id()),
        })
    except GuardrailError as e:
        return jsonify({"error": str(e)}), 429 if "Rate limit" in str(e) else 400
    except AgentError as e:
        return jsonify({"error": str(e)}), 422
    except Exception:
        return jsonify({"error": "Something went wrong. Please try again."}), 500
    finally:
        if tmp_dir:
            shutil.rmtree(tmp_dir, ignore_errors=True)


@app.route("/download/<token>/<which>")
def download(token, which):
    with _LOCK:
        entry = _RESULTS.get(token)
    if not entry or which not in entry["files"]:
        return jsonify({"error": "File expired or not found."}), 404
    path = entry["files"][which]
    if not os.path.exists(path):
        return jsonify({"error": "File expired."}), 404
    return send_file(path, as_attachment=True,
                     download_name=f"{which}.pdf", mimetype="application/pdf")


# --- UI -------------------------------------------------------------------
INDEX_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Application Agent</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,400;9..144,600;9..144,900&family=Spline+Sans+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
  :root{
    --ink:#16140f; --paper:#f4 ; --paper:#f4efe6; --card:#fffdf8;
    --accent:#c8442a; --accent-deep:#9a3220; --line:#d8d0bf;
    --good:#2f7d4f; --mid:#c08a1e; --bad:#c8442a;
  }
  *{box-sizing:border-box;margin:0;padding:0}
  body{
    background:var(--paper); color:var(--ink);
    font-family:'Spline Sans Mono',monospace;
    min-height:100vh; padding:48px 20px;
    background-image:radial-gradient(circle at 1px 1px,rgba(0,0,0,.04) 1px,transparent 0);
    background-size:22px 22px;
  }
  .wrap{max-width:680px;margin:0 auto}
  header{margin-bottom:36px}
  .kicker{font-size:12px;letter-spacing:.28em;text-transform:uppercase;
    color:var(--accent);font-weight:500}
  h1{font-family:'Fraunces',serif;font-weight:900;font-size:52px;
    line-height:1.02;margin:10px 0 14px;letter-spacing:-.02em}
  .sub{font-size:14px;line-height:1.6;max-width:46ch;color:#5b554a}
  .card{background:var(--card);border:1.5px solid var(--line);
    border-radius:4px;padding:28px;margin-top:24px;
    box-shadow:6px 6px 0 rgba(22,20,15,.08)}
  label{display:block;font-size:12px;letter-spacing:.12em;text-transform:uppercase;
    margin-bottom:8px;color:#5b554a}
  input[type=url]{width:100%;padding:13px 14px;border:1.5px solid var(--line);
    border-radius:3px;font-family:inherit;font-size:14px;background:var(--paper)}
  input[type=url]:focus{outline:none;border-color:var(--accent)}
  .drop{margin-top:20px;border:1.5px dashed var(--line);border-radius:3px;
    padding:22px;text-align:center;cursor:pointer;background:var(--paper);
    transition:border-color .15s}
  .drop:hover{border-color:var(--accent)}
  .drop.has{border-style:solid;border-color:var(--good);color:var(--good)}
  .drop input{display:none}
  button{margin-top:22px;width:100%;padding:15px;border:none;cursor:pointer;
    background:var(--accent);color:#fff;font-family:'Fraunces',serif;
    font-weight:600;font-size:17px;border-radius:3px;letter-spacing:.01em;
    transition:background .15s}
  button:hover:not(:disabled){background:var(--accent-deep)}
  button:disabled{opacity:.5;cursor:not-allowed}
  .steps{margin-top:22px;display:none}
  .steps.on{display:block}
  .step{display:flex;align-items:center;gap:10px;padding:7px 0;
    font-size:13px;color:#9b9384}
  .step.active{color:var(--accent)}
  .step.done{color:var(--good)}
  .dot{width:9px;height:9px;border-radius:50%;border:1.5px solid currentColor;
    flex:none}
  .step.done .dot,.step.active .dot{background:currentColor}
  .err{margin-top:18px;padding:13px 15px;border-left:3px solid var(--bad);
    background:#fbe9e6;font-size:13px;line-height:1.5;display:none;
    white-space:pre-wrap}
  .result{display:none;margin-top:24px}
  .scorebox{display:flex;align-items:baseline;gap:12px;
    border-bottom:1.5px solid var(--line);padding-bottom:14px;margin-bottom:14px}
  .score{font-family:'Fraunces',serif;font-weight:900;font-size:64px;
    line-height:1}
  .score small{font-size:22px;color:#9b9384}
  .scoremeta{font-size:13px;color:#5b554a;line-height:1.5}
  .summary{font-size:13.5px;line-height:1.65;margin:14px 0;color:#3a352d}
  .warn{font-size:12.5px;line-height:1.55;background:#fbf4e3;
    border-left:3px solid var(--mid);padding:10px 13px;margin:12px 0}
  .dls{display:grid;gap:10px;margin-top:16px}
  .dl{display:flex;justify-content:space-between;align-items:center;
    padding:14px 16px;border:1.5px solid var(--line);border-radius:3px;
    text-decoration:none;color:var(--ink);font-size:13px;background:var(--paper);
    transition:transform .1s,border-color .15s}
  .dl:hover{transform:translateX(3px);border-color:var(--accent)}
  .dl .arr{color:var(--accent);font-weight:500}
  footer{margin-top:30px;font-size:11px;color:#9b9384;line-height:1.6}
  .spin{display:inline-block;width:13px;height:13px;border:2px solid #fff;
    border-top-color:transparent;border-radius:50%;animation:s .7s linear infinite;
    vertical-align:-2px;margin-right:7px}
  @keyframes s{to{transform:rotate(360deg)}}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="kicker">Research &rarr; Write &rarr; Score</div>
    <h1>Application<br>Agent</h1>
    <p class="sub">One job URL, one resume. It researches the role, the company,
    and you &mdash; then returns a tailored resume, cover letter, and an honest
    fit score. It doesn't apply for you and it stores nothing.</p>
  </header>

  <div class="card">
    <label for="url">Job posting URL</label>
    <input type="url" id="url" placeholder="https://company.com/careers/role">

    <label class="drop" id="drop">
      <input type="file" id="file" accept="application/pdf">
      <span id="droptext">Drop your resume PDF here, or click to choose</span>
    </label>

    <button id="run">Build my application package</button>

    <div class="steps" id="steps">
      <div class="step" data-s="research"><span class="dot"></span>Researching role, company, resume</div>
      <div class="step" data-s="validate"><span class="dot"></span>Checking research is complete</div>
      <div class="step" data-s="write"><span class="dot"></span>Scoring fit & writing</div>
      <div class="step" data-s="render"><span class="dot"></span>Rendering PDFs</div>
    </div>

    <div class="err" id="err"></div>

    <div class="result" id="result">
      <div class="scorebox">
        <div class="score" id="score">--<small>/100</small></div>
        <div class="scoremeta" id="rolemeta"></div>
      </div>
      <div class="summary" id="summary"></div>
      <div id="warnbox"></div>
      <div class="dls" id="dls"></div>
    </div>
  </div>

  <footer>
    Boundaries: doesn't submit applications &middot; doesn't search for jobs
    &middot; doesn't store data &middot; files expire after 30 minutes.
  </footer>
</div>

<script>
const $=s=>document.querySelector(s);
let chosen=null;

const drop=$('#drop'),file=$('#file');
file.addEventListener('change',()=>{
  if(file.files[0]){chosen=file.files[0];
    drop.classList.add('has');
    $('#droptext').textContent='\u2713 '+chosen.name;}
});
['dragover','dragleave','drop'].forEach(ev=>
  drop.addEventListener(ev,e=>{e.preventDefault();
    if(ev==='dragover')drop.style.borderColor='var(--accent)';
    if(ev==='drop'){const f=e.dataTransfer.files[0];
      if(f){file.files=e.dataTransfer.files;chosen=f;
        drop.classList.add('has');$('#droptext').textContent='\u2713 '+f.name;}}
  }));

const STEP_SEQ=['research','validate','write','render'];
function markStep(stage){
  const i=STEP_SEQ.indexOf(stage);
  document.querySelectorAll('.step').forEach((el,j)=>{
    el.classList.toggle('done',j<i);
    el.classList.toggle('active',j===i);
  });
}

$('#run').addEventListener('click',async()=>{
  const url=$('#url').value.trim();
  $('#err').style.display='none';
  $('#result').style.display='none';
  if(!url){showErr('Please paste a job posting URL.');return;}
  if(!chosen){showErr('Please upload your resume PDF.');return;}

  const btn=$('#run');
  btn.disabled=true;
  btn.innerHTML='<span class="spin"></span>Working\u2026';
  $('#steps').classList.add('on');
  // optimistic step animation while the request is in flight
  let si=0;markStep(STEP_SEQ[0]);
  const tick=setInterval(()=>{si=Math.min(si+1,STEP_SEQ.length-1);
    markStep(STEP_SEQ[si]);},2600);

  const fd=new FormData();
  fd.append('job_url',url);
  fd.append('resume',chosen);
  try{
    const r=await fetch('/apply',{method:'POST',body:fd});
    const d=await r.json();
    clearInterval(tick);
    if(!r.ok){showErr(d.error||'Request failed.');resetBtn();return;}
    document.querySelectorAll('.step').forEach(el=>{
      el.classList.remove('active');el.classList.add('done');});
    showResult(d);
  }catch(e){clearInterval(tick);showErr('Network error. Please try again.');}
  resetBtn();
});

function resetBtn(){
  const btn=$('#run');btn.disabled=false;
  btn.textContent='Build my application package';
}
function showErr(m){
  $('#err').textContent=m;$('#err').style.display='block';
  $('#steps').classList.remove('on');
}
function showResult(d){
  const s=d.fit_score;
  const col=s>=75?'var(--good)':s>=50?'var(--mid)':'var(--bad)';
  const sc=$('#score');
  sc.style.color=col;
  sc.innerHTML=s+'<small>/100</small>';
  $('#rolemeta').textContent=(d.role.title||'Role')+' \u2014 '+(d.role.company||'Company');
  $('#summary').textContent=d.fit_summary||'';
  const wb=$('#warnbox');wb.innerHTML='';
  (d.warnings||[]).forEach(w=>{
    const el=document.createElement('div');el.className='warn';
    el.textContent=w;wb.appendChild(el);});
  const labels={resume:'Tailored resume',cover_letter:'Cover letter',
    fit_report:'Fit report'};
  const dls=$('#dls');dls.innerHTML='';
  Object.entries(d.downloads).forEach(([k,href])=>{
    const a=document.createElement('a');
    a.className='dl';a.href=href;
    a.innerHTML='<span>'+(labels[k]||k)+'</span><span class="arr">Download PDF \u2192</span>';
    dls.appendChild(a);});
  $('#result').style.display='block';
}
</script>
</body>
</html>"""


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
