# PLE entry: Hermes Agent on Gemini 4 Neon

An entry for [Physical-Engineering's Last Exam](https://www.kaggle.com/competitions/physical-engineerings-last-exam). It runs [hermes-agent](https://github.com/NousResearch/hermes-agent) `v0.22.2` (pinned by commit hash) on `google-cloud/gemini-4-neon` with `xhigh` reasoning.

It is built on the competition's Hermes sample. We kept it small on purpose and changed only what a measured or observed failure called for:

| Change to the sample | Why |
|---|---|
| Model `google-cloud/gemini-4-neon`, `REASONING_EFFORT: "xhigh"` | The sample asks for `high` on Gemini unless it is told otherwise |
| The `vision` toolset is switched on, and `vision_analyze` is routed to the task's own model (`vision_route` in `serve.py`) | The sample switches it off, and Hermes' `read_file` refuses images, so the agent could not open a PNG drawing at all |
| `vision_patch.py`: large images are sent as an overview plus full-resolution tiles, a second image (such as a symbol legend) can be shown in the same call, the side call answers the question directly, and it waits up to about 4 minutes when the endpoint is busy | Gemini spends about 1,120 tokens on an image of any size, so a 6800 x 4400 drawing is shrunk. In two counting tests, Gemini 4 Hydrogen counted every symbol correctly in 6 of 6 tries with tiles and in 0 of 6 without. In one dev run 5 of 12 image calls were lost to a busy endpoint; with the wait, none of 13 |

We also tested four general notes appended to the task instruction ("deliver early", "hard limits first", "audit against the task", "complete final message"). They did not help in our dev runs, so they are not part of this entry.

## How it works

For each task, `serve.py`:

1. Creates a clean Hermes home folder with a `config.yaml` and the `task_env` plugin, so nothing carries over between tasks.
2. Starts a `taskbridge.Relay`, which lets the `hermes` process reach the task container over local HTTP.
3. Runs `hermes chat --query-file <instruction> --format stream-json` with a `--run-budget` that makes Hermes' wrap-up notice arrive `BUDGET_MARGIN_SEC` before the task's time limit.
4. Returns Hermes' last answer as `final_message` and logs the token usage.

The `task_env/` plugin is a Hermes terminal backend that runs every shell command inside the task container through the relay. Hermes' file tools go through the terminal backend, so they work on the task container too. If a task provides MCP servers, `serve.py` registers their relay URLs in `config.yaml`.

**Images.** `vision_analyze` reads the image from the task container and sends it to the same model and endpoint as the main loop, in a side call. The answer comes back as text. An image larger than about 2,200 px goes out as an overview plus up to 16 tiles. The agent can also pass a `region` to look at one part, and a `reference_url` to show a legend next to it.

**Context compaction.** Summaries of older turns go through the OpenAI-compatible `MODEL_BASE_URL` as well (`auxiliary.compression`).

**Timeouts.** Model requests may take up to 1 hour and stay silent for up to 30 minutes, so long reasoning is not cut off.

Toolsets that need internet access, a browser, a desktop or a person (`web`, `browser`, `image_gen`, `clarify` and others) stay off: see `DISABLED_TOOLSETS` in `serve.py`.

| File | Purpose |
|---|---|
| `submission.yaml` | Model, reasoning level, pinned install of Hermes, start command |
| `serve.py` | Writes the per-task Hermes config, runs `hermes`, returns its final answer |
| `task_env/` | Hermes terminal backend for the task container |
| `taskbridge.py` | Serve protocol and local HTTP relay, unchanged from the sample |
| `vision_patch.py` | Install-time patch for the image tool: tiles, reference image, direct question, waiting when busy. Ours |
| `thinking_patch.py` | Install-time patch from the sample. It only matters for Claude models |
| `artifacts/` | Dev-set outputs, exported by the competition kit |

## Where the dev artifacts come from

12 of the 29 dev tasks have artifacts. **Only one of them was made with the model we submit.** The others come from two cheaper models, run with effort `high`, compaction at 180,000 tokens and more API retries. The reward is our local grader's score. All 12 tasks are graded by program, so no LLM judge was used.

| Task | Model | Image viewing | Reward |
|---|---|---|---|
| `wind-diaphragm-shear` | Gemini 4 Neon, `xhigh` | off (commit `627a8c2`) | 0.329 |
| `data-hall-device-takeoff` | Gemini 3.5 Flash-Lite | on | 0.174 |
| `data-hall-mep-routing` | Gemini 3.5 Flash-Lite | on | 0.000 |
| `data-hall-mep-routing-offset` | Gemini 3.5 Flash-Lite | off | 0.000 |
| `seismic-diaphragm-shear` | Gemini 3.5 Flash-Lite | off | 0.148 |
| `roof-deck-design` | Gemini 3.5 Flash-Lite | off | 0.133 |
| `mv-conveyance-study` | Gemini 3.5 Flash-Lite | off, with the four notes | 0.079 |
| `frame-extension-method` | Gemini 3.1 Flash-Lite | on | 0.098 |
| `cooling-water-flush-plan` | Gemini 3.1 Flash-Lite | on | 0.017 |
| `data-center-site-model` | Gemini 3.1 Flash-Lite | on | 0.000 |
| `division-26-specifications` | Gemini 3.1 Flash-Lite | on | 0.000 |
| `heat-rejection-life-cycle-cost` | Gemini 3.1 Flash-Lite | on | 0.000 |

Where a task had several runs, we chose by a fixed order that ignores the score: the strongest model first, then image viewing on before off, then no notes before notes, then the newest image tool. The runs with images on used a tool version that also reminded the agent to pass the legend. The submitted tool leaves that reminder out, because we had not shown that it helps.

`artifacts/manifest.json` records the run behind every file.

## Check it

From the root of the [competition kit](https://ple-bench.com/competition/guide):

```bash
uv run python -m kit check <this folder>
uv run python eval/run.py <this folder> --tasks wind-diaphragm-shear
```

## Licence

Apache-2.0, see `LICENSE`. `serve.py`, `task_env/`, `taskbridge.py` and `thinking_patch.py` come from the competition's Hermes sample (Copyright 2026 Google LLC, Apache-2.0); `serve.py` and `submission.yaml` are modified as described above.
