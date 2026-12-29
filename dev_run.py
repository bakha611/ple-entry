"""One PLE dev run on a GitHub machine: `check` (official kit check) or `task` (official evaluation of one dev task).

Only free keys are passed on: no MODEL_PROXY_* and no JUDGE_*, so nothing here can spend money.
"""
import json, os, pathlib, re, shutil, subprocess, sys, time, urllib.error, urllib.request

TMP = pathlib.Path(os.environ["RUNNER_TEMP"]); PLE = TMP / "ple"; ENTRY = TMP / "entry"; UP = TMP / "upload"; ENV = TMP / "local.env"
JOB = json.loads(pathlib.Path("job.json").read_text())
KEY = os.environ.get("GEMINI_API_KEY", "").strip(); HF = os.environ.get("HF_TOKEN", "").strip()
LIMIT = re.compile(r"HTTP 429|code: 429|RESOURCE_EXHAUSTED|exceeded your current quota|rate.?limit(ed)? (exceeded|reached|hit)|API call failed", re.I)


def prepare():
    """The kit wants the entry at the root of its own Git repository."""
    if not KEY: sys.exit("the GEMINI_API_KEY secret is missing")
    if not ENTRY.exists():
        shutil.copytree(pathlib.Path("entries") / JOB["entry"], ENTRY)
        git = ["git", "-C", str(ENTRY), "-c", "user.name=ci", "-c", "user.email=ci@localhost"]
        for a in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "entry"]): subprocess.run(git + a, check=True)
    ENV.touch(mode=0o600); ENV.write_text(f"GEMINI_API_KEY={KEY}\n" + (f"HF_TOKEN={HF}\n" if HF else ""))


def kit_env():
    return {k: v for k, v in os.environ.items() if not k.startswith(("MODEL_PROXY", "JUDGE_"))}


def day_limit_hit():
    """One tiny request: is today's free limit used up?"""
    model = re.search(r"^model_api:\s*gemini/(\S+)", (ENTRY / "submission.yaml").read_text(), re.M).group(1)
    q = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                               json.dumps({"model": model, "messages": [{"role": "user", "content": "Reply ok."}]}).encode(),
                               {"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    try: urllib.request.urlopen(q, timeout=60).read(); return False
    except urllib.error.HTTPError as e: return e.code == 429 and "PerDay" in e.read().decode(errors="replace")
    except OSError: return False


def check():
    prepare()
    p = subprocess.run(["uv", "run", "--no-sync", "python", "-m", "kit", "check", str(ENTRY), "--env-file", str(ENV)], cwd=PLE, env=kit_env(), capture_output=True, text=True)
    out = p.stdout + p.stderr; print(out[-5000:])
    # This entry has no artifacts and no google-cloud model, so "ready to submit" is not expected: the live stages must pass.
    missing = [s for s in ("build", "model", "listen", "smoke", "mcp") if f"[PASS] {s}:" not in out]
    if missing: sys.exit(f"stages that did not pass: {missing}")
    print("the live stages all passed")


def task():
    if not HF: print("::notice::HF_TOKEN is not set, so the dev task was skipped"); return
    prepare(); out = TMP / "run"; t0 = time.time()
    if day_limit_hit(): sys.exit("today's free limit is used up")
    with open(TMP / "eval.log", "w") as f:
        code = subprocess.run(["uv", "run", "--no-sync", "python", "eval/run.py", str(ENTRY), "--env-file", str(ENV), "--tasks", JOB["task"],
                               "--trials", "1", "--attempts", "1", "--no-export", "--out", str(out)], cwd=PLE, env=kit_env(), stdout=f, stderr=subprocess.STDOUT).returncode
    try: res = json.loads((out / "results.json").read_text())["tasks"][0]
    except (OSError, ValueError, LookupError): res = {}
    s = dict(JOB, exit=code, wall=round(time.time() - t0), score=res.get("score"), measured=res.get("measured"), status=res.get("status"), tokens=res.get("tokens"),
             graded_by=res.get("graded_by"), requests=0, serve_status=None, valid=False, why="", machine="github ubuntu-24.04")
    final = ""
    for r in out.glob("attempt*/jobs/dev/*/result.json"):
        s["serve_status"] = ((json.loads(r.read_text()).get("agent_result") or {}).get("metadata") or {}).get("serve_status")
        eg = r.parent / "agent" / "egress.log"
        s["requests"] += eg.read_text(errors="replace").count('"kind": "allowed"') if eg.exists() else 0
        for f in [r.parent / "deliverables" / "final_message.md", *(r.parent / "agent").glob("*.txt"), r.parent / "agent" / "serve.log"]:
            if f.exists(): final += f.read_text(errors="replace")[-1500:]
    # Same validity rules as the laptop queue (run_vision.py)
    if LIMIT.search(final): s["why"] = "ended on an API limit" if day_limit_hit() else "ended on an API outage"
    elif not res.get("measured"): s["why"] = "not measured"
    elif s["serve_status"] != "completed": s["why"] = f"serve status {s['serve_status']}"
    else: s["valid"] = True
    UP.mkdir(); (UP / "summary.json").write_text(json.dumps(s, indent=1))
    for n in ("results.json", "export.json"):
        if (out / n).exists(): shutil.copy(out / n, UP / n)
    if (out / "artifacts").exists(): shutil.copytree(out / "artifacts", UP / "artifacts")
    for f in UP.rglob("*"):
        if f.is_file() and any(k and k.encode() in f.read_bytes() for k in (KEY, HF)): shutil.rmtree(UP); sys.exit("a key was found in the results: nothing is uploaded")
    with open(os.environ["GITHUB_OUTPUT"], "a") as f: f.write("ran=yes\n")
    print(json.dumps(s, indent=1))
    if not res: print((TMP / "eval.log").read_text(errors="replace")[-3000:])
    if not s["valid"]: sys.exit(f"run not valid: {s['why']}")


if __name__ == "__main__": {"check": check, "task": task}[sys.argv[1]]()
