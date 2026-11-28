# 0307. A stop by a signal keeps what a model thinker paid for

## Status

Accepted. Refines 0244.

## Date

2026-11-28

## Context

Every green CI run on `main` deploys checky.rocks. The deploy runs `docker compose up -d`, which stops the
`watch` container with SIGTERM. Since 0244, `checky` turns SIGTERM into `SystemExit`. The runner caught only
`Exception`, so `SystemExit` went past it. The run never reached the write gate: everything the thinker had
emitted was lost, although its model calls were paid for. The row of the run stayed `running`.

On checky.rocks on 2026-11-28, `triage.change` was stopped this way 6 times between 19:03 and 20:23 UTC. It sorts
6,302 changes with the decision model, and one pass takes about 31 minutes. The board kept 0 of its answers, so
nothing after `triage.change` ran, and the live export stayed at 18:56 UTC.

Docker sends SIGKILL 10 seconds after SIGTERM. On the live board, `link.change` emitted and submitted 6,302 notes
in 10 seconds for its whole run. The submit of a stopped `triage.change` pass is about as large.

## Decision

- The runner catches `SystemExit` and `KeyboardInterrupt` around `thinker.run`. For a model thinker (type `llm`
  or `decision_model`) it treats the stop like `ModelUnavailable`: what the thinker emitted and kept is
  submitted, and the run is `partial`. A model thinker's output is complete at every model call
  (docs/thinkers.md), so this is safe. A run that got nowhere is `skipped`.
- A deterministic thinker gives no such promise between two `ctx.emit` calls, and its work costs nothing to run
  again. Its stopped run is `skipped`, and its earlier output stays current.
- The error of such a run is `stopped by a signal (SystemExit)` or `stopped by a signal (KeyboardInterrupt)`.
  After the run is finished on the board, the runner raises the stop again, and the process ends.
- The `watch` service in `deploy/compose.yaml` has `stop_grace_period: 60s`, so the submit has time before
  Docker kills the process.

## Consequences

- A stopped `triage.change` pass keeps the changes it sorted. The next start asks only for the rest. The same
  holds for `adr.retro`, `judge.finding`, `briefing.today` and `answer.agent`.
- A stopped deterministic run is `skipped` and runs again at the next start.
- A SIGKILL, after 60 seconds or by `kill -9`, still loses the run and leaves a `running` row (0290).
- The model request that the signal interrupted is in the usage log with its worst case (0244), but not in the
  cost of the run.
- The server copy of `deploy/compose.yaml` is not written by the deploy script. The grace period is live only
  after it is copied there by hand.

## Alternatives rejected

- A flag that the gateway checks before the next request: a long Opus request would run into the SIGKILL, and
  the run would be lost again.
- Submitting the output of a deterministic thinker too: a stop between two `ctx.emit` calls could submit a note
  without its relations.
