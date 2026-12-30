"""PLE dev runs on GitHub machines, free models only.

  plan   lists the tasks this model still needs
  gate   decides whether today's free limit leaves room for one more run
  task   official evaluation of one dev task
  check  official kit check (by hand, not part of the queue)

MODEL_PROXY_* is never passed on and the judge is a free model, so nothing here can spend money.
State is kept in the names of the uploaded results: <model>.<task>.<status>.<requests>.d<day>
"""
import datetime as dt, json, os, pathlib, re, shutil, subprocess, sys, time, urllib.error, urllib.request

TMP = pathlib.Path(os.environ["RUNNER_TEMP"]); PLE = TMP / "ple"; ENTRY = TMP / "entry"; UP = TMP / "upload"; ENV = TMP / "local.env"
PLAN = json.loads(pathlib.Path("plan.json").read_text())
MODEL = os.environ["DEV_MODEL"]; TASK = os.environ.get("DEV_TASK", ""); DAY = os.environ.get("DEV_DAY", "0")
JOB = {"entry": PLAN["models"][MODEL], "task": TASK}
JUDGE_CALLS = 5  # assumed judge requests per graded run
KEY = os.environ.get("GEMINI_API_KEY", "").strip(); HF = os.environ.get("HF_TOKEN", "").strip()
LIMIT = re.compile(r"HTTP 429|code: 429|RESOURCE_EXHAUSTED|exceeded your current quota|rate.?limit(ed)? (exceeded|reached|hit)|API call failed", re.I)


def output(k, v):
    with open(os.environ["GITHUB_OUTPUT"], "a") as f: f.write(f"{k}={v}\n")


def results():
    """(model, task, status, requests, created) of every result uploaded so far, over all workflow runs."""
    rows, page = [], 1
    while True:
        q = urllib.request.Request(f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/actions/artifacts?per_page=100&page={page}",
                                   headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"], "Accept": "application/vnd.github+json"})
        got = json.loads(urllib.request.urlopen(q, timeout=60).read())["artifacts"]
        for a in got:
            m = re.fullmatch(r"(flash\d+)\.([a-z0-9-]+)\.([a-z]+)\.(\d+)\.d\d+", a["name"])
            if m: rows.append((m[1], m[2], m[3], int(m[4]), dt.datetime.fromisoformat(a["created_at"].replace("Z", "+00:00"))))
        if len(got) < 100: return rows
        page += 1


def used_today(rows):
    """Requests of this model since the free limit was reset (08:00 UTC)."""
    now = dt.datetime.now(dt.timezone.utc); reset = now.replace(hour=8, minute=0, second=0, microsecond=0)
    if now < reset: reset -= dt.timedelta(days=1)
    today = [r for r in rows if r[4] >= reset]; is_judge = PLAN["judge"].startswith("gemini-3.5") == (MODEL == "flash35")
    return sum(r[3] for r in today if r[0] == MODEL) + (JUDGE_CALLS * len(today) if is_judge else 0)


def plan():
    rows = [r for r in results() if r[0] == MODEL]; left = []
    for t in PLAN["tasks"]:
        mine = [r[2] for r in rows if r[1] == t]
        if "ok" not in mine and mine.count("bad") + mine.count("ungraded") < PLAN["max_tries"]: left.append(t)
    print(f"{MODEL}: {len(left)} tasks left: {left}"); output("tasks", json.dumps(left))


def gate():
    used = used_today(results()); go = used <= PLAN["max_requests_a_day"] and not day_limit_hit()
    print(f"::notice::{MODEL}: about {used} requests used today" + ("" if go else ", so this run waits for tomorrow")); output("go", "yes" if go else "no")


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
    model = re.search(r"^model_api:\s*gemini/(\S+)", (pathlib.Path("entries") / JOB["entry"] / "submission.yaml").read_text(), re.M).group(1)
    q = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                               json.dumps({"model": model, "messages": [{"role": "user", "content": "Reply ok."}]}).encode(),
                               {"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    try: urllib.request.urlopen(q, timeout=60).read(); return False
    except urllib.error.HTTPError as e: return e.code == 429 and "PerDay" in e.read().decode(errors="replace")
    except OSError: return False


def dns_ok():
    """Can a container on its own Docker network look up the model server? The judge runs in one."""
    subprocess.run(["docker", "network", "create", "devdns"], capture_output=True)
    p = subprocess.run(["docker", "run", "--rm", "--network", "devdns", "python:3.11-slim", "python", "-c",
                        "import socket; socket.create_connection(('generativelanguage.googleapis.com', 443), 20)"], capture_output=True, text=True)
    if p.returncode: print("lookup from a container failed:", p.stderr.strip()[-200:])
    return p.returncode == 0


def fix_dns():
    """Gives Docker public DNS servers and restarts it. Only on GitHub's throwaway machines."""
    if os.environ.get("GITHUB_ACTIONS") != "true": return
    f = pathlib.Path("/etc/docker/daemon.json"); d = json.loads(f.read_text()) if f.exists() else {}
    subprocess.run(["sudo", "tee", str(f)], input=json.dumps(d | {"dns": ["8.8.8.8", "1.1.1.1"]}), text=True, stdout=subprocess.DEVNULL, check=True)
    subprocess.run(["sudo", "systemctl", "restart", "docker"], check=True); time.sleep(10)


def read_results(out):
    try: return json.loads((out / "results.json").read_text())["tasks"][0]
    except (OSError, ValueError, LookupError): return {}


def check():
    prepare()
    p = subprocess.run(["uv", "run", "--no-sync", "python", "-m", "kit", "check", str(ENTRY), "--env-file", str(ENV)], cwd=PLE, env=kit_env(), capture_output=True, text=True)
    out = p.stdout + p.stderr; print(out[-5000:])
    # This entry has no artifacts and no google-cloud model, so "ready to submit" is not expected: the live stages must pass.
    missing = [s for s in ("build", "model", "listen", "smoke", "mcp") if f"[PASS] {s}:" not in out]
    if missing: sys.exit(f"stages that did not pass: {missing}")
    print("the live stages all passed")


def task():
    if TASK not in PLAN["tasks"]: sys.exit("unknown task")
    prepare(); out = TMP / "run"; t0 = time.time()
    env = kit_env() | {"JUDGE_BASE_URL": "https://generativelanguage.googleapis.com/v1beta/openai", "JUDGE_API_KEY": KEY, "JUDGE_MODEL": PLAN["judge"]}
    if not dns_ok():
        fix_dns()
        if not dns_ok(): sys.exit("this machine has no working network inside Docker: nothing was run")
    with open(TMP / "eval.log", "w") as f:
        code = subprocess.run(["uv", "run", "--no-sync", "python", "eval/run.py", str(ENTRY), "--env-file", str(ENV), "--tasks", JOB["task"],
                               "--trials", "1", "--attempts", "1", "--no-export", "--out", str(out)], cwd=PLE, env=env, stdout=f, stderr=subprocess.STDOUT).returncode
    res = read_results(out); regrades = 0
    while str(res.get("status")).startswith("grader failed") and regrades < 3 and time.time() - t0 < 4 * 3600:  # the agent is done: only grade again
        regrades += 1; print(f"grading again, round {regrades}: {res['status'][:200]}", flush=True)
        if not dns_ok(): fix_dns()
        time.sleep(60)
        with open(TMP / "eval.log", "a") as f:
            code = subprocess.run(["uv", "run", "--no-sync", "python", "eval/run.py", "--regrade", str(out), "--env-file", str(ENV)], cwd=PLE, env=env, stdout=f, stderr=subprocess.STDOUT).returncode
        res = read_results(out)
    s = dict(JOB, exit=code, wall=round(time.time() - t0), score=res.get("score"), measured=res.get("measured"), status=res.get("status"), tokens=res.get("tokens"),
             graded_by=res.get("graded_by"), requests=0, serve_status=None, regrades=regrades, valid=False, why="", machine="github ubuntu-24.04")
    final = ""
    for r in out.glob("attempt1/jobs/dev/*/result.json"):  # not attempt1-regrade*: those hold no agent run
        s["serve_status"] = ((json.loads(r.read_text()).get("agent_result") or {}).get("metadata") or {}).get("serve_status")
        eg = r.parent / "agent" / "egress.log"
        s["requests"] += eg.read_text(errors="replace").count('"kind": "allowed"') if eg.exists() else 0
        for f in [r.parent / "deliverables" / "final_message.md", *(r.parent / "agent").glob("*.txt"), r.parent / "agent" / "serve.log"]:
            if f.exists(): final += f.read_text(errors="replace")[-1500:]
    # Same validity rules as the laptop queue (run_vision.py)
    label = "bad"
    if LIMIT.search(final):
        label = "limit" if day_limit_hit() else "outage"; s["why"] = f"ended on an API {label}"
        if label == "limit": s["requests"] = max(s["requests"], PLAN["max_requests_a_day"] + 1)
    elif s["serve_status"] != "completed": s["why"] = f"serve status {s['serve_status']}"
    elif not res.get("measured"): s["why"] = "the agent finished, the grading did not"; label = "ungraded"
    else: s["valid"] = True; label = "ok"
    s["judge"] = PLAN["judge"]
    UP.mkdir(); (UP / "summary.json").write_text(json.dumps(s, indent=1))
    for n in ("results.json", "export.json"):
        if (out / n).exists(): shutil.copy(out / n, UP / n)
    if (out / "artifacts").exists(): shutil.copytree(out / "artifacts", UP / "artifacts")
    if label == "ungraded":  # the kit exports graded tasks only, so save the agent's files with its own function
        trial = next(out.glob("attempt1/jobs/dev/*/result.json")).parent
        p = subprocess.run(["uv", "run", "--no-sync", "python", "-c", "import sys, pathlib; from kit import export; print(export.task_folder(*map(pathlib.Path, sys.argv[1:]))[1])",
                            str(trial), str(UP / "ungraded" / TASK)], cwd=PLE, capture_output=True, text=True)
        print("saved without a grade:", (p.stdout + p.stderr).strip()[-300:] or "ok")
    for f in UP.rglob("*"):
        if f.is_file() and any(k and k.encode() in f.read_bytes() for k in (KEY, HF)): shutil.rmtree(UP); sys.exit("a key was found in the results: nothing is uploaded")
    output("name", f"{MODEL}.{TASK}.{label}.{s['requests']}.d{DAY}")
    print(json.dumps(s, indent=1))
    if label != "ok": print((TMP / "eval.log").read_text(errors="replace")[-3000:]); print(f"::warning::{TASK}: {s['why']}")
    if label == "bad": sys.exit(1)


if __name__ == "__main__": {"plan": plan, "gate": gate, "check": check, "task": task}[sys.argv[1]]()
