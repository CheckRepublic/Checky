# 0238. checky watch is checky run in a loop

## Status

Accepted. Extends 0009. Refined by 0280 (a question does not wait for a round).

## Date

2026-11-28

## Context

Checky ran once per `checky run` and wrote a static export. It should follow its sources by itself. It must
still run on one machine with a clone and `uv`, without anything else to install or operate. A second run on
the same board already does only what has new input (0009, 0151), so the run loop is the base.

## Decision

- `checky watch <repo>...` is one process for one or more repos. A round per repo updates the sources when it is time (0239), runs every thinker
  that has new input under the board lock, and writes the export when a run was executed, selected again or
  retired, or when there is no export yet. Then it sleeps for `--interval` seconds (default 60).
- Live operation adds no service that must run: no message broker, no database server, no scheduler. On a
  server the same command runs as a second process next to the dashboard (0243).
- `checky run` is unchanged. Stopping `checky watch` leaves the board as valid as after `checky run`.
- A round that fails is logged and the next round tries again. A source that cannot be reached keeps its
  last state, so the command works without a network.

## Consequences

- A question from the Ask page waits for the board lock while a round runs, at most one run long.
- The dashboard server starts no runs. It still reads only the export (0090).
- The field `trigger` of the manifest is still read by no code: every thinker runs on new input.

## Alternatives rejected

- A scheduler outside (cron, a workflow): works with `checky run`, but then nothing fetches the sources and
  each setup needs its own wiring.
- The dashboard server starts runs: it has no clone and no Git in the deployed image, and a run would live
  and die with a web request.
- A daemon with a queue of events: the thinkers run per input set, not per event, so events would be
  collected into one round again.
