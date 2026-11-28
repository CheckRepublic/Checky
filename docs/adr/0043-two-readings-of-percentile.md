# 0043. Two readings of "percentile", and every cut-off is a setting

## Status

Accepted. Refined by 0192.

## Date

2026-11-28

## Context

The concept says "percentile within the repo" in three places: the hotspot value, the detector
thresholds and the ranking factors. Most files have no commit in twelve months, so the table of
churn is mostly zeros. The detectors also need a few cut-offs that are not percentiles.

## Decision

- The rank of a value is the share of the other rows with a smaller value. The lowest value has
  rank 0, a single highest value has rank 1, equal values share the lower rank. The hotspot value
  and the factors reach and activity use this rank. A file without a commit has hotspot 0.
  Hotspot summaries round these percentiles down to one decimal and show at most 99.9.
- "At or above a percentile" means at or above the value at that percentile, interpolated between
  its two neighbours. This is the cut of ADR 0072, and hotspots use the same function as
  `detector.untested`. Hubs and oversized modules use the same formula. A value of 0 is never
  flagged.
- Every cut-off is in `config/ranking.yaml` under `thresholds`, also the ones that are not
  percentiles: `unstable_max_instability`, `oversized_median_factor`,
  `knowledge_island_min_commits`, `duplicate_max_file_bytes`. The briefing has its own part
  `briefing`. A repo file may override each of them under `ranking:`.

## Consequences

- The same detectors run on a repo with 13 files and on one with 12,000.
- In a repo with little activity two commits in a year can already be "more than 98% of the
  files". The finding states the number of commits next to the percentile.

## Alternatives rejected

- The share of rows with a value less than or equal: a file without any commit would get the
  rank of all the other files without a commit, and a complex file that nobody touches would be a
  hotspot.
- Fixed numbers in the detectors: they would fit one of the three repos.
