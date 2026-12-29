# Dev runs on GitHub's machines

This branch is not the competition entry (that is `hermes-neon-v2`). It runs one public dev task of
[Physical-Engineering's Last Exam](https://github.com/google-research/ple) on a cheaper, free model, to fill gaps in the dev results.

- `job.json`: the entry and the task. Pushing to this branch starts the run.
- `entries/`: the harness with a cheaper model in `submission.yaml`.
- `dev_run.py`: checks the machine, runs the official evaluation, reports whether the run is valid.

The dev tasks are access-controlled, so only the exported deliverables and the score are uploaded, never the task files or full logs.
