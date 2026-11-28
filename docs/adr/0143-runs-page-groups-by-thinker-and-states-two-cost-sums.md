# 0143. Runs page groups by thinker and states two cost sums

## Status
Accepted

## Date
2026-11-28

## Context
The export of Artemis lists 147 runs of 34 thinkers. The page showed a table per thinker and below it a flat table of all runs, in the order of the export. Nine of its 13 snapshots are quarter starts that carry metrics only, and nothing told their runs apart from the runs on key snapshots. The manifest states two sums since record 0130: `usage` is everything spent on the board, `usage_analysis` is the cost of the runs whose output is shown. The page read only the first. The run records also carry up to 20 `rejections` each, which the page did not show.

## Decision
- One table: a line per thinker with runs, notes, rejected notes, tokens, cost and share of cost. A line opens the runs of that thinker, in the order of the frames of the manifest. A thinker with a run that is not "done", with an error text or with rejected notes starts open.
- A run row says whether its frame is the whole repository, a key snapshot ("full") or a light one ("metrics only"). Rejections are listed below the runs with kind, reason and summary.
- The tiles show `usage_analysis` as the cost of the analysis on screen. When `usage` is higher, the hint names it as the sum of all runs on the board.
- The block of a thinker has the id `runs-<thinker>`, so a link can open it.
- The shared types gain `Manifest.usage_analysis` and `Run.rejections`.

## Consequences
- The 147 runs of Artemis are 34 lines. The answer to "which thinker costs what" is the first table.
- A failed attempt that was tried again stays visible in the open list of its thinker, marked as replaced.

## Alternatives rejected
- Group by frame: the question of the Efficiency criterion is about thinkers and models, not about snapshots.
- Keep the flat table below the grouped one: the same rows twice.
