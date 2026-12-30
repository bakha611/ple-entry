# Dev runs on GitHub's machines

This branch is not the competition entry (that is `hermes-neon-v2`). It runs public dev tasks of
[Physical-Engineering's Last Exam](https://github.com/google-research/ple) on two cheaper, free models, to fill gaps in the dev results.

- `plan.json`: the tasks, the models, the judge and the daily limit. Pushing to this branch starts the queue.
- `entries/`: the harness with a free model in `submission.yaml`. `flash35-tiles3` was used for one run on 29 December (`data-hall-mep-routing-offset`).
- `dev_run.py`: picks the open tasks, keeps to the daily limit, runs the official evaluation, reports whether the run is valid.

Judge-graded tasks are scored here by Gemini 3.5 Flash-Lite, not by the official judge, so these scores are only a rough guide.
The dev tasks are access-controlled, so only the exported deliverables and the scores are uploaded, never the task files or full logs.
