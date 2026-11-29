# 0012. Current notes are the output of the last completed run per thinker and frame

## Status
Accepted. Refined by 0311 and 0316.

## Date
2026-11-28

## Context
The board keeps every version. A view must show only one: the result of the latest analysis for each snapshot. Findings must be comparable between runs.

## Decision
- "Current" means the notes in `output_ids` of the last run with status `done` per thinker and frame. The order comes from the run sequence number.
- Reads, search, counts and the export use current notes by default. Older notes stay on the board.
- A finding carries a finding key: the detector plus its subject, as `<detector>:<subject refs sorted and joined with |>`. Example: `cycle.module:billing|orders`.
- A `finding.candidate` without a finding key is refused.

## Consequences
- A new run replaces the view without deleting anything.
- The same finding in two runs has the same key. The double-run test compares rank and finding key of the top findings.
- A run that failed or was skipped never changes what is current.

## Alternatives rejected
None named in the build plan. Deleting old notes is excluded, because the board is append only.
