# 0188. The drift page shows merged and split cycles and what was not compared

## Status

Accepted. Follows 0062.

## Date

2026-11-28

## Context

drift.diff writes `cycle_merged`, `cycle_split` and `api_path_unresolved`, and a `metric_delta` may have no
value on one side. The drift page knew none of them: the items had no label, were in no table, and a missing
side was printed as "?".

## Decision

- Merged and split cycles are rows of the cycle table, with the number of cycles before and after. In the
  module graph a merged cycle marks its modules like a new cycle. A split or shrink marks only the modules that left (0209).
- `api_path_unresolved` is one sentence under the endpoint table: how many entries of each snapshot were left
  out of the comparison, with a link to the note. It is absent from the ranked differences and their totals (0205).
- A side without a value reads "not defined".

## Consequences

Every drift item type the board writes has a place on the page.

## Alternatives rejected

A table of its own for coverage: it would hold one row per pair.
