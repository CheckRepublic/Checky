# 0327. Requests to the decision model go out at the same time

## Status

Accepted. Refines 0015.

## Date

2026-11-29

## Context

A decision thinker asks Jev once per item: per finding, per change, per drift item, per pair of
decisions, per review comment. The requests went out one after the other, so a run waited for the sum
of all answers. The requests of one run do not depend on each other.

## Decision

- `ctx.models.jev_ahead(requests)` sends the open requests of a run at once, at most 64 at the same
  time, in mode `live` only. A request with a kept answer is not sent. `CHECKY_JEV_PARALLEL` sets
  another number, and 1 sends the requests one after the other as before.
- The thinker keeps its loop. Its `jev` call with the same request gets the answer, or raises what
  the request raised. Usage, the token budget and the hook for an answer that came in work at that
  call, in the order of the calls.
- `triage.finding`, `triage.change`, `classify.drift`, `relate.adr` and `tone.comment` send ahead.
  `answer.agent` asks once per question and stays as it is.
- An answer is written to the kept answers as soon as it is in.

## Consequences

- Notes, rejections and relations are the same as before, so no thinker gets a new version.
- A run that stops at a refused answer loses nothing: the refusal is raised at its own item.
- A run that ends early, at a budget or at a service error, has paid for the requests that were in
  flight. Their answers are kept, so the next run does not pay again. Their tokens are in the usage
  log and not in the record of that run.
- The token budget of a thinker is checked before the requests go out and at each `jev` call. It can
  be passed by the requests that were in flight. The limits in money hold per request as before:
  each one reserves its worst case under the lock of the usage log.
- Not measured against the service: no key was at hand. A test with a slow stand-in server shows
  12 requests open at the same time, each settled in the log, and a setting of 3 holds them to 3.

## Alternatives rejected

- Threads inside each thinker: five copies of the same code, and the bookkeeping of a run is not
  safe across threads.
- An asynchronous gateway: every thinker and the runner would change for the same effect.
- A default of 8, the first value: it was too few for the team that runs the service. 64 is the
  number it asked for. How the service answers that many requests at once was not measured here.
