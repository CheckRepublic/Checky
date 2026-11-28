# 0024. Ranking formula with configurable defaults

## Status
Accepted

## Date
2026-11-28

## Context
A report with hundreds of warnings is not useful. The order of findings must be the same on every run, and the team wants to tune it.

## Decision
- score = severity x reach x activity x confidence.
- Severity per detector, from 0 to 1, in `config/ranking.yaml`. Examples: rule violation 1.0, module cycle 0.9, hotspot 0.7, file cycle 0.6, hub 0.5, duplicates 0.4. Other detectors are listed there too. Unlisted detectors get 0.3.
- Reach: percentile of the files that depend on the place, directly or indirectly.
- Activity: percentile of commits to the affected files in the twelve months before the snapshot.
- Confidence: share of the involved edges that the resolver resolved through an import.
- A missing factor is 0.5 and shows a hint. Reach and activity have a floor of 0.05.
- Ties: higher severity first, then the finding key in alphabetical order.
- Detector thresholds are percentiles inside the repo. A repo file can override any value under `ranking:`.

## Consequences
- No model takes part in the order (see 0014).

## Alternatives rejected
None named in the build plan.
