"""End-to-end stage tests: real Pi, a scripted model, and a local evaluator.

They test the harness mechanics, not engineering skill. Run one scenario with
`python tests/test_stages.py NAME`, or all of them (in parallel) without a name.
"""
import asyncio, base64, http.server, json, os, pathlib, subprocess, sys, tempfile, threading, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
GOOD = "id,value\n" + "".join(f"R{i:02d},{i}\n" for i in range(1, 21))

def bash(cmd): return {"tool": "bash", "args": {"command": cmd}}
def put(name, text): return bash(f"cat > {name} <<'EOF'\n{text}EOF")
def role(text):
    if "independent checker of an engineering" in text: return "checker"
    if "independent checker recomputed" in text: return "repair"
    if "Time check" in text: return "finalise"
    if "previous turn ended" in text: return "resume"
    return "solve"

WRITE = [put("register.csv", GOOD), "Delivered register.csv"]
FOUND = ["register.csv row R07: 7, should be 70 (source: spec 3.2)"]
FIX = GOOD.replace("R07,7\n", "R07,70\n")
S = {  # name: (stages, budget seconds, script per role)
  "premature": ("resume,blind,guard", 120, {"solve": [bash("echo looking"), 400], "resume": WRITE, "checker": ["NO PROBLEMS"]}),
  "premature_off": ("", 120, {"solve": [bash("echo looking"), 400]}),
  "timeout": ("resume,blind,guard", 30, {"solve": [bash("sleep 25")], "finalise": WRITE, "checker": ["NO PROBLEMS"]}),
  "good_fix": ("resume,blind,guard", 120, {"solve": WRITE, "checker": FOUND, "repair": [put("register.csv", FIX), "Fixed R07"]}),
  "bad_fix": ("resume,blind,guard", 120, {"solve": WRITE, "checker": FOUND, "repair": [put("register.csv", "id,value\nR07,70\n"), bash("echo x > stray.txt"), "Fixed R07"]}),
  "bad_fix_unguarded": ("resume,blind", 120, {"solve": WRITE, "checker": FOUND, "repair": [put("register.csv", "id,value\nR07,70\n"), "Fixed R07"]}),
  "tamper": ("resume,blind,guard", 120, {"solve": WRITE, "checker": [bash("echo broken > register.csv"), "NO PROBLEMS"]}),
}

def text_of(m):
    c = m.get("content")
    return c if isinstance(c, str) else "".join(b.get("text", "") for b in c or [])

def model(script, seen):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            msgs = body["messages"]
            last = max(i for i, m in enumerate(msgs) if m["role"] == "user")
            who = role(text_of(msgs[last]))
            n = sum(m["role"] == "assistant" for m in msgs[last:])
            calls = {c["id"] for m in msgs for c in m.get("tool_calls") or []}
            answered = {m.get("tool_call_id") for m in msgs if m["role"] == "tool"}
            seen.append((who, n, len(calls - answered)))
            step = script[who][min(n, len(script[who]) - 1)]
            if step == 400:
                self.send_response(400); self.end_headers(); self.wfile.write(b'{"error":{"message":"bad"}}'); return
            if isinstance(step, str): delta, fin = {"role": "assistant", "content": step}, "stop"
            else:
                delta = {"role": "assistant", "tool_calls": [{"index": 0, "id": f"c{time.time_ns()}", "type": "function",
                         "function": {"name": step["tool"], "arguments": json.dumps(step["args"])}}]}
                fin = "tool_calls"
            self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
            for ch in ({"delta": delta, "finish_reason": None}, {"delta": {}, "finish_reason": fin}):
                self.wfile.write(b"data: " + json.dumps({"id": "x", "object": "chat.completion.chunk", "choices": [{"index": 0, **ch}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}).encode() + b"\n\n")
            self.wfile.write(b"data: [DONE]\n\n")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv.server_port

async def evaluate(port, work, budget):
    from websockets.asyncio.client import connect
    logs, done = [], None
    async with connect(f"ws://127.0.0.1:{port}", max_size=2**24, ping_interval=None) as ws:
        await ws.send(json.dumps({"type": "task", "protocol": 1, "session": os.path.basename(work), "instruction": "Write register.csv",
            "workdir": work, "limits": {"agent_timeout_sec": budget, "exec_timeout_sec": 600}, "mcp_servers": []}))
        async def answer(m):
            r = {"type": "result", "id": m["id"], "ok": True}
            try:
                if m["type"] == "exec":
                    p = await asyncio.create_subprocess_exec("bash", "-c", m["command"], cwd=work, stdin=asyncio.subprocess.DEVNULL,
                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
                    out, _ = await p.communicate()
                    r.update(exit_code=p.returncode, output=out.decode(), truncated=False, timed_out=False)
                elif m["type"] == "read_file":
                    d = open(os.path.join(work, m["path"]), "rb").read()
                    r.update(content_b64=base64.b64encode(d).decode(), size=len(d), truncated=False)
                else:
                    t = os.path.join(work, m["path"]); os.makedirs(os.path.dirname(t), exist_ok=True)
                    with open(t, "ab" if m.get("append") else "wb") as f: f.write(base64.b64decode(m["content_b64"]))
                    r["size"] = os.path.getsize(t)
            except OSError as e: r.update(ok=False, error=str(e))
            await ws.send(json.dumps(r))
        jobs = []
        async for frame in ws:
            m = json.loads(frame)
            if m["type"] in ("done", "error"): done = m; break
            if m["type"] == "log": logs.append(m.get("text", ""))
            elif "id" in m: jobs.append(asyncio.create_task(answer(m)))
        for j in jobs: j.cancel()
    return done, logs

async def main(name):
    stages, budget, script = S[name]
    seen = []
    os.environ.update(PLE_STAGES=stages, MODEL_NAME="mock", MODEL_API_KEY="k", MODEL_BASE_URL=f"http://127.0.0.1:{model(script, seen)}/v1")
    for k in ("ANTHROPIC_BASE_URL", "GOOGLE_GEMINI_BASE_URL"): os.environ.pop(k, None)
    import harness, taskbridge, socket
    with socket.socket() as s: s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    server = asyncio.create_task(taskbridge.serve_forever(harness.solve, port)); await asyncio.sleep(0.5)
    with tempfile.TemporaryDirectory(prefix="ple-") as work:
        t0 = time.time(); done, logs = await evaluate(port, work, budget); took = time.time() - t0
        f = pathlib.Path(work, "register.csv")
        got = f.read_text() if f.exists() else None
        final = (done or {}).get("final_message")
        want = {"premature_off": None, "good_fix": FIX, "bad_fix_unguarded": "id,value\nR07,70\n"}.get(name, GOOD)
        ok = done is not None and got == want and took < budget and not pathlib.Path(work, "stray.txt").exists()
        ok = ok and all(orphans == 0 for *_, orphans in seen)
        if name in ("bad_fix", "timeout", "premature", "tamper"): ok = ok and final == "Delivered register.csv"
    server.cancel()
    print(f"{'PASS' if ok else 'FAIL'} {name:18s} {took:5.1f}s calls={[w + str(n) for w, n, _ in seen]} final={final!r}", flush=True)
    if not ok: print("  got", repr(got)[:200], "done", done, "\n  ", "\n   ".join(logs[-14:]), "\n  ", seen, flush=True)
    os._exit(0 if ok else 1)

if __name__ == "__main__":
    if len(sys.argv) > 1: asyncio.run(main(sys.argv[1]))
    procs = [subprocess.Popen([sys.executable, __file__, n]) for n in S]
    sys.exit(max([p.wait() for p in procs]))
