# 0073. Report cohorts with sparse inputs

## Status

Accepted. Refined by 0157.

## Date

2026-11-28

## Context

A snapshot pair can have repo metrics even when there are no changes, visible markers, or findings. The comparison also needs clear time boundaries.

## Decision

Require metric input and make changes, markers and findings optional for `cohort.ai`. Cite the repo metrics used for the pair. Report only pairs that span the cutoff. Use the configured history start and the later snapshot as the window bounds. The cutoff starts the after period at UTC midnight. Use the mean Gregorian month for rates. Count rework when a strictly later change touches a recorded file within 14 days. Count a change in the rework base only when the later snapshot gives it all 14 days of follow-up.

## Consequences

Empty groups retain their sizes. Rates with no denominator are null. A detector without an analysed finding has no measured count. File-based shares depend on the paths recorded in commit notes.

## Alternatives rejected

Requiring every kind would suppress the report for a pair with zero visible markers or findings. Dividing by the number of months with changes would drop inactive months.
