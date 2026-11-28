# 0139. A pair thinker names a part that only one snapshot has

## Status
Accepted. Refines 0062.

## Date
2026-11-28

## Context
A pair thinker compares notes of two snapshots. The runner starts it when a required kind has a note in any frame it can see, so one of the two snapshots is enough. Three thinkers run per pair: `drift.diff`, `classify.drift` and `cohort.ai`. `drift.diff` already compared only what both sides have, but it did not say what was missing. `cohort.ai` wrote a period with empty metrics for a snapshot without repo metrics and said nothing. `classify.drift` reads the drift items of its own pair and has no part per snapshot.

## Decision
- A pair thinker writes nothing for a part that only one of its snapshots has, and it says so with `ctx.log`, naming the snapshot.
- `drift.diff`: no graph at one snapshot: no items, and the log names the snapshot without a graph. Metric notes or an `api.surface` note at one snapshot only: the items that rest on them are missing, and the log names the snapshot that has them. The output does not change, so the version stays.
- `cohort.ai`: the period of a snapshot without repo metrics keeps the counts of its changes and states no metric. The log says so, and the report has a caveat with the label of the snapshot. Version 1.1.0. Without repo metrics at both snapshots there is no report, and the log says so.

## Consequences
- A light step next to a key snapshot logs one line about `api.surface`, because endpoints are read at key snapshots only.
- A reader of the period comparison sees why a column is empty.

## Alternatives rejected
- Do not start a pair thinker unless both snapshots have every required kind: the runner would need to know which kinds a thinker reads per snapshot and which per pair.
- No report from `cohort.ai` when one snapshot has no metrics: the counts of the changes do not depend on them.
