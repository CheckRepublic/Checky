# 0297. The watcher retries an unfinished run when its input changes or later

## Status

Accepted. Refines 0151 and 0238.

## Date

2026-11-28

## Context

`checky watch` runs a round every 60 seconds (0238). A run that did not finish (status `partial`, `skipped` or
`failed`) never counts as done (0151), so the next round ran it again with the same input. The round counted
as a change and wrote the export again. Three costs followed:

- Every open dashboard page reloads its data within 30 seconds of a new export (0241), so once a minute, all
  day.
- Each retry adds a row to the `runs` table, and the export lists the rows: about 1,440 rows per day for each
  unfinished thinker and frame.
- A model answer that was refused is asked again, and paid again, every minute. `briefing.today` asks once for
  each of its two roles.

On checky.rocks on 2026-11-28 the watcher had spent 9.08 of its 10 USD day budget. When the budget is used,
every model thinker stops with `BudgetExceeded` in every round, and the rounds above repeat every minute until
00:00 UTC. 0151 accepts that "a refused item may be asked again at every invocation". 0238 made an invocation
happen every 60 seconds without revisiting that.

## Decision

- `Runner.changed` is set only when something that a view shows changes: a run that ends `done` or `partial`,
  an earlier run that is selected again, and output that is retired. A `skipped` or `failed` run leaves the
  earlier output current, so it writes no export.
- `Runner` takes `retry_after`, a map from a run id to the `time.monotonic()` value before which that run is
  not tried again. `None`, the default, keeps the old behaviour: `checky run`, `ask`, `review` and the tests
  try an unfinished run at every invocation.
- With the map, a `done` run removes its entry. A `partial` run without an error misses only refused answers:
  it waits for new input. Every other unfinished run, after a stop or an error, waits `RETRY_SECONDS` (600
  seconds). A run that is done for the same input is still selected first.
- A run that waits for its retry time has not followed its input. While a thinker behind the decisions
  waits like this, the round does not count the verdicts as followed (0270), so they still wait.
- The run id contains the input hash, so new input gives a new run id, and that run runs at once.
- `checky watch` keeps one map for the whole process and passes it to every round. A restart starts with an
  empty map.

## Consequences

- A refused answer is asked again after a restart or with new input, not every minute.
- A run stopped by the budget is tried again within 10 minutes after the budget day changes.
- The Runs page shows a skipped or failed attempt only with the next export.
- After a deploy every unfinished run is tried once.
- `checky run` keeps its behaviour: it still retries an unfinished run at every invocation.

## Alternatives rejected

- Storing the back-off on the board: a restart should try every unfinished run once anyway.
- Changing `find_done_run` so it matches unfinished runs too: `checky run` would then never finish the work.
