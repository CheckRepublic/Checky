# 0157. Compare cohorts with observable follow-up

## Status

Accepted. Refines 0073 and 0139.

## Date

2026-11-28

## Context

The full groups can cover different dates. Changes just before the later snapshot may have too
little follow-up to observe rework. A detector may leave no usable count at one snapshot.

## Decision

Write a report only when the earlier snapshot is before the cutoff and the later one is at or
after it. Use that pair for every panel on the bonus page.

Record the first and last change in each group in UTC. When a marked group exists, also measure
changes without a visible marker in its inclusive date range. Compute rework across the whole
after period. Include only changes with 14 days of follow-up in the base, and record that base.

Find each detector's writer in the current finding candidates from either snapshot. A completed
run gives a count, including zero. The scanner import checks only the newest snapshot. An
explicit `not_analysed` candidate takes priority and shows as “not analysed”. If coverage is
unknown, show “no finding recorded”. Calculate a delta only when both counts are known and below
the cap.

## Consequences

The same-period group limits the effect of comparing different times. Hotspots are measured at
the later snapshot. The report describes observed differences.

## Alternatives rejected

Equal follow-up for all changes would require waiting to report the freshest changes. Treating a
missing detector count as zero would show false increases when coverage changes.
