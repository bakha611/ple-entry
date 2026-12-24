"""Deliverable snapshots and deterministic regression checks.

Everything runs inside the task container through `session.exec`. Nothing here
knows about any particular task: a deliverable is a file that the agent created
or changed since the task started.
"""

from __future__ import annotations

import json
import shlex
from typing import Any

BACKUP = "/tmp/.guard"

# Runs in the task container. Prints {path: facts} for files changed since the
# baseline; facts are what a harmful edit destroys (parsing, rows, members).
SCAN = r'''
import csv, hashlib, io, json, os, sys, zipfile
mode, base_path, roots = sys.argv[1], sys.argv[2], sys.argv[3:]
SKIP = {"node_modules", "__pycache__", "venv"}
LIVE = (".db", ".sqlite", ".sqlite3", "-wal", "-shm", "-journal", ".lock")
MAX = 50_000_000
def walk():
    seen = set()
    for root in roots:
        for d, dirs, files in os.walk(root):
            # Hidden folders hold caches and the live state of task apps, never to be rolled back.
            dirs[:] = [x for x in dirs if x not in SKIP and not x.startswith(".")]
            for f in files:
                if f.startswith(".") or f.endswith(LIVE): continue
                p = os.path.join(d, f)
                r = os.path.realpath(p)
                if r in seen or not os.path.isfile(p): continue
                seen.add(r)
                yield p
def facts(name, data):
    ext = os.path.splitext(name)[1].lower()
    out = {"size": len(data), "ok": len(data) > 0}
    try:
        if ext == ".json": json.loads(data.decode("utf-8-sig"))
        elif ext == ".csv":
            out["rows"] = sum(1 for r in csv.reader(io.StringIO(data.decode("utf-8-sig"))) if any(c.strip() for c in r))
        elif ext == ".py": compile(data, name, "exec")
        elif ext == ".pdf": out["ok"] = data[:5] == b"%PDF-"
        elif ext == ".ifc": out["ok"] = b"ISO-10303-21" in data[:200] and b"END-ISO-10303-21" in data[-200:]
        elif ext in (".zip", ".xlsx", ".xlsm", ".docx", ".pptx"):
            z = zipfile.ZipFile(io.BytesIO(data))
            out["ok"] = z.testzip() is None
            if ext == ".zip":
                out["members"] = {i.filename: facts(i.filename, z.read(i)) for i in z.infolist()
                                  if not i.is_dir() and i.file_size < MAX}
            elif ext in (".xlsx", ".xlsm"):
                out["rows"] = sum(z.read(n).count(b"<row ") for n in z.namelist() if n.startswith("xl/worksheets/"))
    except Exception as e:
        out["ok"], out["error"] = False, f"{type(e).__name__}: {e}"[:200]
    return out
if mode == "baseline":
    st = {p: [os.stat(p).st_size, os.stat(p).st_mtime_ns] for p in walk()}
    os.makedirs(os.path.dirname(base_path), exist_ok=True)
    json.dump(st, open(base_path, "w")); print(json.dumps({"files": len(st)}))
else:
    base, out = json.load(open(base_path)), {}
    for p in walk():
        s = os.stat(p)
        if base.get(p) == [s.st_size, s.st_mtime_ns] or s.st_size > MAX: continue
        data = open(p, "rb").read()
        out[p] = dict(facts(p, data), sha=hashlib.sha256(data).hexdigest(), new=p not in base)
    if mode == "save":
        import shutil
        dest = os.path.join(os.path.dirname(base_path), "good")
        shutil.rmtree(dest, ignore_errors=True)
        for p in out:
            t = dest + p; os.makedirs(os.path.dirname(t), exist_ok=True); shutil.copy2(p, t)
    print(json.dumps(out))
'''

ROW_DROP = 0.8  # losing over a fifth of a table's rows counts as damage


def damage(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
  """Lists the ways `after` is structurally worse than `before`.

  Only losses count. Different numbers are never damage, since correcting
  numbers is what a repair is for.
  """
  found = []
  for path, old in before.items():
    new = after.get(path)
    if new is None:
      found.append(f"{path}: removed")
      continue
    if old.get("ok") and not new.get("ok"):
      found.append(f"{path}: no longer valid ({new.get('error', 'empty or corrupt')})")
      continue
    if new.get("rows", 0) < ROW_DROP * old.get("rows", 0):
      found.append(f"{path}: rows {old['rows']} -> {new.get('rows', 0)}")
    found += [f"{path}!{d}" for d in damage(old.get("members", {}), new.get("members", {}))]
  return found


class Guard:
  """Tracks what the agent delivered and can restore the last good version."""

  def __init__(self, session: Any):
    self.session = session
    self.roots = list(dict.fromkeys([session.workdir, "/app", "/filesystem"]))
    if session.workdir == "/":  # never walk a whole container
      self.roots = self.roots[1:]
    self.dir = f"{BACKUP}-{session.task.get('session', 'task')}"
    self.ready = False

  async def _scan(self, mode: str) -> dict[str, Any] | None:
    args = " ".join(map(shlex.quote, [mode, f"{self.dir}/base.json", *self.roots]))
    out = f"{self.dir}/out.json"
    r = await self.session.exec(
        f"mkdir -p {shlex.quote(self.dir)} && python3 {shlex.quote(self.dir)}/scan.py {args}"
        f" > {shlex.quote(out)}", 300)
    if r.get("exit_code") != 0 or r.get("timed_out"):
      await self.session.log(f"guard: {mode} failed: {str(r.get('output'))[-300:]}")
      return None
    return json.loads(await self.session.read_file(out))

  async def baseline(self) -> None:
    await self.session.write_file(f"{self.dir}/scan.py", SCAN)
    self.ready = await self._scan("baseline") is not None

  async def changed(self, save: bool = False) -> dict[str, Any] | None:
    return await self._scan("save" if save else "scan") if self.ready else None

  async def restore(self, paths: list[str], drop: list[str] = ()) -> bool:
    """Puts `paths` back to the last `changed(save=True)` and deletes `drop`.

    `drop` holds only files the agent itself created after that save.
    """
    cmd = " && ".join(
        f"mkdir -p {shlex.quote(p.rsplit('/', 1)[0] or '/')} &&"
        f" cp -p {shlex.quote(self.dir + '/good' + p)} {shlex.quote(p)}" for p in paths)
    if drop:
      cmd = " && ".join(filter(None, [cmd, "rm -f -- " + " ".join(map(shlex.quote, drop))]))
    return not cmd or (await self.session.exec(cmd, 120)).get("exit_code") == 0
