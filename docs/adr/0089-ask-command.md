# 0089. checky ask writes the question under its own run and can succeed without an answer

## Status
Accepted. Refined by 0130, 0160 and 0210.

## Date
2026-11-28

## Context
The dashboard calls `checky ask` and renders what it prints (see 0017). A typed question must be on the board like every other note, and the dashboard must be able to tell "no answer" from a crash.

## Decision
- The command writes the question through the write gate under a run with thinker id `ask.cli`, type `feeder`, frame `repo`. The run is recorded with `start_run` and `finish_run`, so the note has a run on record.
- `valid_from` of the question is the time of asking. This is the one place where a clock is read: a question is an event.
- Events are current only as output of the current run (0130). So each run of `ask.cli` keeps the typed questions of the run before it: its `output_ids` are the earlier ones plus the new question. A refused question leaves the earlier ones in place.
- Subject: the persona when one is given, and the repo. Without `--persona` the payload holds an empty persona and `answer.agent` decides it.
- Then the runner runs with `only={"answer.agent"}` over the discovered catalogue, using
  the recorded frames (0160). It adds the answer thinker if the earlier board did not list it (0210).
- With `--json` stdout holds exactly one JSON object: `question`, `answer`, `notes`, `relations`, `error`, `usage`. The runner log is not printed.
- The exit code is 0 also when there is no answer. `error` then holds the reason: the skipped or failed run, or the last rejection.
- After the run the export is written again unless `--no-export`.
- An unknown persona, an empty question and an invalid `--as-of` end with exit code 2.

## Consequences
- The same call also rebuilds stale answers to earlier questions. This can make one call slower.
- Every typed question stays current, next to the saved questions of `feed.config`. `answer.agent` reads both. No command removes a typed question.
- Concurrent CLI writers wait for the board lock (0160).
- `notes` holds the notes the answer names by id. The results of its queries come from the export.
- The export rewrites the whole folder of the repo on every question.

## Alternatives rejected
- A feeder thinker for typed questions: the catalogue has 34 fixed rows.
- A non-zero exit code without an answer: the dashboard would have to parse stderr.
