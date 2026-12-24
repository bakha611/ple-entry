# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Staged Pi coding agent harness (`@earendil-works/pi-coding-agent`).

Based on the official submission template. One Pi session solves the task and is
resumed if it stops early or runs long; a second, fresh session recomputes the
key results without seeing the first one's; and a repair that damages the files
is undone (`guard.py`). Pi runs in the serve container while the
task's files live in the task container. `task-tools.ts` replaces Pi's built-in
`read`, `write`, `edit`, and `bash` tools with versions that operate on the task
container through `taskbridge.Relay`, and the task's MCP servers are proxied
through the same relay. Pi's agent loop handles model calls, tool execution,
retries, and conversation compaction, returning its last response as the final
message.

The model is configured from the environment variables set by the evaluator in
`models.json` for each task. Claude and Gemini models use their native APIs
under Pi's built-in provider names (`anthropic` and `google`) so Pi's catalog
supplies their limits, thinking support, and image input capabilities. Any other
model uses the OpenAI-compatible `MODEL_BASE_URL` and `MODEL_API_KEY` under a
custom `model` provider with `UNKNOWN_MODEL` limits.
"""

from __future__ import annotations

import asyncio
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
from typing import Any

import guard
import taskbridge

HERE = pathlib.Path(__file__).resolve().parent
# npm ci, from package-lock.json
PI = shutil.which("pi") or str(HERE / "node_modules" / ".bin" / "pi")
# pi's --thinking level: off, minimal, low, medium, high, xhigh or max
THINKING = "max"
# stop pi this long before the deadline (less on short tasks) so its answer
# arrives
STOP_BEFORE_SEC = 90
CATALOG_TIMEOUT_SEC = 30
# Request features the Google Cloud route for Claude refuses. pi leaves them
# out, and the Anthropic API works without them too.
COMPAT = {
    "supportsStrictTools": False,
    "supportsMidConvoEffort": False,
    "supportsMidConvoSystemMessages": False,
    "supportsMidConvoToolChanges": False,
}
# A model pi's catalog does not know gets these limits; tune them for yours.
UNKNOWN_MODEL = {"input": ["text"], "contextWindow": 128000, "maxTokens": 16384}
NOTE = (
    "You are working on an engineering task. Your tools act on the task's Linux"
    " container, whose working directory is {workdir}; it has no internet"
    " access. Read the whole instruction and the files it points to, put every"
    " deliverable exactly where and in the format the instruction asks, and"
    " check what you wrote. Save a complete first version of every deliverable"
    " early, then improve it: work that is not on disk when time runs out is"
    " lost. Compute numbers with code rather than by hand. If the task supplies"
    " numbered requirements and asks for a register or matrix of them, cover"
    " every one. If a service refuses a direct request, use the tools you were"
    " given for it. When you are done, reply with a short summary of what you"
    " delivered and where."
)
# Which mechanisms run, for ablations: PLE_STAGES="" is the original template.
STAGES = set(
    filter(None, os.environ.get("PLE_STAGES", "resume,blind,guard").split(","))
)
MAIN_SHARE = 0.60  # of the time limit: solving, before a stop to finalise
FINAL_SHARE = 0.75  # ... finalising ends here
BLIND_SHARE = 0.88  # ... the blind recomputation ends here
MAX_RESUMES = 4
MIN_STAGE_SEC = 240  # do not start a stage with less time than this
REPORT_LIMIT = 12000

CHECKER_NOTE = (
    "You check engineering work. Your tools act on the task's Linux container,"
    " whose working directory is {workdir}; it has no internet access. You"
    " never change the work you are checking, and you never send, create or"
    " edit anything in the task's applications; reading them is fine."
)
RESUME = (
    "Your previous turn ended before the work was finished. About {minutes}"
    " minutes remain. Check which deliverables exist on disk, then continue"
    " from where you were and finish all of them."
)
FINALISE = (
    "Time check: about {minutes} minutes remain. Stop exploring alternatives."
    " Write complete versions of every deliverable now with the best results"
    " you have, check that they open, and finish."
)
BLIND = (
    "You are the independent checker of an engineering task that a colleague"
    " has already done. Your tools act on the task container; its working"
    " directory is {workdir}.\n\nFiles the colleague created or changed:\n"
    "{files}\n\nWork in this order. (1) Do NOT open those files yet. From the"
    " instruction and the original inputs alone, list the results that decide"
    " whether the work is right (governing values, limits, selections, counts),"
    " and compute the most consequential ones yourself with code. Save them to"
    " {scratch}/blind.json. (2) Only then open the colleague's files and compare"
    " value by value, and check that every requirement and requested file is"
    " covered. (3) For each mismatch, go back to the source and decide who is"
    " right.\n\nDo not modify the colleague's files; write only under"
    " {scratch}. Reply with the confirmed problems only, each with the file and"
    " location, their value, your value, and the source that settles it. If you"
    " found none, reply exactly NO PROBLEMS.\n\nThe instruction your colleague"
    " was given:\n\n{instruction}"
)
REPAIR = (
    "An independent checker recomputed your results from the original inputs"
    " and reports the problems below. The checker can be wrong: verify each"
    " against the source before changing anything, fix the ones that are real,"
    " and leave the rest alone. Keep everything already correct. About"
    " {minutes} minutes remain. Then reply with the full final summary of what"
    " you delivered and where.\n\n{report}"
)


def provider() -> tuple[str, dict[str, Any]]:
  """Returns the Pi provider name and its `models.json` entry.

  Returns:
    A tuple of `(provider_name, provider_config)`.
  """
  if os.environ.get("ANTHROPIC_BASE_URL"):
    return "anthropic", {
        "baseUrl": os.environ["ANTHROPIC_BASE_URL"],
        "api": "anthropic-messages",
        "apiKey": "$ANTHROPIC_API_KEY",
        "compat": COMPAT,
    }
  if os.environ.get("GOOGLE_GEMINI_BASE_URL"):
    return "google", {
        "baseUrl": os.environ["GOOGLE_GEMINI_BASE_URL"] + "/v1beta",
        "api": "google-generative-ai",
        "apiKey": "$GEMINI_API_KEY",
    }
  return "model", {
      "baseUrl": os.environ["MODEL_BASE_URL"],
      "api": "openai-completions",
      "apiKey": "$MODEL_API_KEY",
  }


def in_catalog(name: str, model: str, env: dict[str, str]) -> bool:
  """Checks whether Pi's built-in model catalog recognizes `model`.

  If the probe hangs beyond `CATALOG_TIMEOUT_SEC` or fails, returns `False` so
  the model is configured explicitly with `UNKNOWN_MODEL` limits.

  Args:
    name: Provider name (`anthropic`, `google`, or `model`).
    model: Model identifier string.
    env: Subprocess environment variables for the Pi CLI probe.

  Returns:
    `True` if `(name, model)` appears in `pi --list-models`, else `False`.
  """
  try:
    out = subprocess.run(
        [PI, "--offline", "--list-models", model],
        env=env,
        capture_output=True,
        text=True,
        timeout=CATALOG_TIMEOUT_SEC,
        check=False,
    ).stdout
  except (subprocess.TimeoutExpired, OSError):
    return False
  return any(line.split()[:2] == [name, model] for line in out.splitlines())


def configure(
    agent_dir: pathlib.Path,
    relay: taskbridge.Relay,
    session: taskbridge.Session,
    env: dict[str, str],
) -> tuple[str, str]:
  """Writes Pi's model, settings, and MCP configuration files for a task.

  Args:
    agent_dir: Directory where Pi reads its configuration files.
    relay: Local HTTP relay for the task container and its MCP servers.
    session: Active task session.
    env: Environment dictionary passed to Pi subprocesses.

  Returns:
    A tuple of `(provider_name, model_name)`.
  """
  model = os.environ["MODEL_NAME"]
  name, config = provider()
  models = agent_dir / "models.json"
  # `pi --list-models` reads the provider here
  models.write_text(json.dumps({"providers": {name: config}}))
  if not in_catalog(name, model, env):
    config["models"] = [{"id": model, "name": model, **UNKNOWN_MODEL}]
    models.write_text(json.dumps({"providers": {name: config}}))
  settings = {
      "defaultProjectTrust": "never",
      "quietStartup": True,
      "cacheWarming": "off",
      "retry": {"maxRetries": 6, "maxAgentDelayMs": 60000},
  }
  (agent_dir / "settings.json").write_text(json.dumps(settings))
  servers = {
      s["name"]: {"url": relay.mcp_url(s["name"]), "timeout": 300}
      for s in session.mcp_servers
  }
  (agent_dir / "mcp.json").write_text(json.dumps({"mcpServers": servers}))
  return name, model


class Run:
  """Tracks JSON stream events from a single Pi subprocess run."""

  def __init__(self, session: taskbridge.Session, model: str):
    self.session, self.model, self.replies = session, model, 0
    self.text, self.finished = "", False

  async def on_event(self, event: dict[str, Any]) -> None:
    """Processes a parsed JSON event from Pi, updating final message and usage.

    Args:
      event: Decoded JSON event dictionary from Pi's stdout stream.
    """
    kind, message = event.get("type"), event.get("message") or {}
    if kind == "message_end" and message.get("role") == "assistant":
      self.replies += 1
      text = "\n".join(
          b.get("text", "")
          for b in message.get("content") or []
          if b.get("type") == "text"
      )
      if text.strip():
        self.text = text.strip()
      # Only a reply that calls no tool and was not cut off ends the work.
      self.finished = message.get("stopReason") == "stop" and bool(text.strip())
      if message.get("stopReason") == "error":
        await self.session.log(
            f"pi: model error: {message.get('errorMessage')}"
        )
      # input_tokens counts cached prompt tokens too
      u = message.get("usage") or {}
      await self.session.usage(
          self.model,
          input_tokens=u.get("input", 0)
          + u.get("cacheRead", 0)
          + u.get("cacheWrite", 0),
          output_tokens=u.get("output", 0),
          cache_read_tokens=u.get("cacheRead", 0),
      )
    elif kind == "tool_execution_start":
      await self.session.log(
          f"pi: {event.get('toolName')} {json.dumps(event.get('args'))[:300]}"
      )
    elif kind in ("auto_retry_start", "compaction_start"):
      await self.session.log(f"pi: {kind} {json.dumps(event)[:300]}")

  async def on_line(self, line: bytes) -> None:
    """Parses a raw stdout line from Pi as JSON and forwards it to `on_event`.

    Args:
      line: Raw line bytes emitted by Pi.
    """
    try:
      event = json.loads(line)
    except ValueError:
      return
    if isinstance(event, dict):
      await self.on_event(event)


def finalised(done: taskbridge.Finished, run: Run) -> bool:
  """Whether Pi ended by itself with a closing answer."""
  return run.finished and not done.stopped and done.code == 0


class Stage:
  """A session whose clock runs out `until` seconds before the real one.

  `taskbridge.run_process` caps the time it holds back at a quarter of what is
  left, which would let a stage run into the next one's time.
  """

  def __init__(self, session: taskbridge.Session, until: float):
    self._session, self._until = session, until

  def __getattr__(self, name: str) -> Any:
    return getattr(self._session, name)

  def time_left(self) -> float | None:
    left = self._session.time_left()
    return None if left is None else left - self._until


class Agent:
  """One Pi conversation that can be resumed after it stops."""

  def __init__(self, session, name, model, env, work, sessions, note=NOTE):
    self.session, self.name, self.model = session, name, model
    self.env, self.work, self.sessions = env, work, sessions
    self.note, self.started = note.format(workdir=session.workdir), False

  async def turn(self, prompt: str, until: float) -> tuple[Any, Run]:
    """Sends `prompt` and runs Pi until it ends or `until` seconds remain."""
    argv = [
        PI, "--print", "--mode", "json", "--session-dir", str(self.sessions),
        *(["--continue"] if self.started else []),
        "-nc", "-ns", "-np", "-na", "-e", str(HERE / "task-tools.ts"),
        "--provider", self.name, "--model", self.model,
        "--thinking", THINKING,
        "--append-system-prompt", self.note,
    ]
    run = Run(self.session, self.model)
    done = await taskbridge.run_process(
        argv, Stage(self.session, until), env=self.env, cwd=str(self.work),
        on_line=run.on_line, stdin=prompt.encode(), stop_before_sec=0,
        log_prefix="pi: ",
    )
    self.started = self.started or run.replies > 0
    return done, run


async def solve(session: taskbridge.Session) -> str:
  """Solves one task: solve, resume, blind recheck, guarded repair.

  Args:
    session: Active task session.

  Returns:
    The final message for the grader.

  Raises:
    RuntimeError: If Pi exits before the model produces any assistant reply.
  """
  budget = session.time_left() or 6 * 3600.0
  left = lambda: session.time_left() if session.deadline else budget
  minutes = lambda until: max(1, int((left() - until) / 60))
  end = min(STOP_BEFORE_SEC, budget * 0.1)
  # Seconds that must remain when each stage stops.
  after = lambda share: max(end, budget * (1 - share))
  with tempfile.TemporaryDirectory(
      prefix="pi-", dir=os.environ.get("HOME") or None,
      ignore_cleanup_errors=True,
  ) as scratch:
    root = pathlib.Path(scratch)
    for d in ("agent", "work", "main", "blind"):
      (root / d).mkdir()
    async with taskbridge.Relay(session) as relay:
      env = relay.env()
      env.update(
          PI_CODING_AGENT_DIR=str(root / "agent"), PI_OFFLINE="1",
          PI_SKIP_VERSION_CHECK="1", PI_TELEMETRY="0", NODE_NO_WARNINGS="1",
          TASK_WORKDIR=session.workdir,
      )
      name, model = await asyncio.to_thread(
          configure, root / "agent", relay, session, env
      )
      agent = lambda d, note: Agent(
          session, name, model, env, root / "work", root / d, note)
      watch = guard.Guard(session)
      if STAGES & {"blind", "guard"}:
        try:
          await watch.baseline()
        except taskbridge.TaskError as exc:
          await session.log(f"guard: off: {exc}")

      main = agent("main", NOTE)
      staged = "resume" in STAGES
      until = after(MAIN_SHARE) if staged else end
      done, run = await main.turn(session.instruction, until)
      replies, resumes = run.replies, 0
      while staged and not finalised(done, run) and resumes < MAX_RESUMES:
        until = after(FINAL_SHARE)
        if left() - until < min(MIN_STAGE_SEC, budget * 0.05):
          break
        resumes += 1
        prompt = FINALISE if done.stopped else RESUME
        if not main.started:
          prompt = "{instruction}"
        await session.log(f"stage: resume {resumes} (stopped={done.stopped})")
        done, run = await main.turn(
            prompt.format(minutes=minutes(until), instruction=session.instruction), until)
        replies += run.replies
        session.final_message = run.text or session.final_message
      if not replies:
        raise RuntimeError(
            f"pi exited with {done.code} before the model answered:"
            f" {done.stderr[-2000:]}")
      if run.text:
        session.final_message = run.text

      try:
        checker = agent("blind", CHECKER_NOTE)
        await review(session, checker, main, watch, after, left, minutes, end)
      except taskbridge.TaskError as exc:
        await session.log(f"stage: review stopped: {exc}")
  return session.final_message or "(pi stopped without a final message)"


async def review(session, checker, main, watch, after, left, minutes, end):
  """Blind recomputation, then a repair that is undone if it breaks files."""
  need = min(MIN_STAGE_SEC, (left() or 0) * 0.5)
  before = await watch.changed(save=True)
  if "blind" not in STAGES or not before or not main.started:
    return
  if left() - after(BLIND_SHARE) < need:
    return
  scratch = f"{watch.dir}/check"
  answer = session.final_message
  await session.log(f"stage: blind check of {len(before)} files")
  done, run = await checker.turn(
      BLIND.format(workdir=session.workdir, scratch=scratch,
                   files="\n".join(sorted(before)[:200]),
                   instruction=session.instruction),
      after(BLIND_SHARE))
  if "guard" in STAGES:  # the checker must not have touched the deliverables
    seen = await watch.changed() or {}
    moved = [p for p in before if seen.get(p, {}).get("sha") != before[p]["sha"]]
    if moved:
      await session.log(f"guard: checker changed {len(moved)} files, restoring")
      await watch.restore(moved)
  report = run.text
  if not finalised(done, run) or report.strip(" .*\n").upper() == "NO PROBLEMS":
    await session.log("stage: nothing to repair")
    return
  if left() - end < need:
    return
  await session.log("stage: repair")
  done, run = await main.turn(
      REPAIR.format(minutes=minutes(end * 2), report=report[:REPORT_LIMIT]), end * 2)
  if finalised(done, run):
    session.final_message = run.text
  if "guard" in STAGES:
    now = await watch.changed()
    broken = guard.damage(before, now) if now is not None else []
    # An interrupted repair can leave files that disagree with each other.
    if broken or not finalised(done, run):
      await session.log(f"guard: repair undone: {broken[:5] or 'unfinished'}")
      created = [p for p in now or {} if p not in before and now[p]["new"]]
      await watch.restore(list(before), created)
      session.final_message = answer
