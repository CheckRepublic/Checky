# 0073. Report cohorts with sparse inputs

## Status

Accepted

## Date

2026-11-28

## Context

A snapshot pair can have repo metrics even when there are no changes, visible markers, or findings. The comparison also needs clear time boundaries.

## Decision

Require metric input and make changes, markers and findings optional for `cohort.ai`. Cite the repo metrics used for the pair. Use the configured history start and the later snapshot as the window bounds. The cutoff starts the after period at UTC midnight. Use the mean Gregorian month for rates. Count rework when a strictly later change touches a recorded file within 14 days.

## Consequences

Empty groups retain their sizes. Rates with no denominator are null. Findings that only report missing analysis stay out of detector counts. File-based shares depend on the paths recorded in commit notes.

## Alternatives rejected

Requiring every kind would suppress the report for a pair with zero visible markers or findings. Dividing by the number of months with changes would drop inactive months.
