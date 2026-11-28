# 0204. Give drift verdicts timing and rename context

## Status

Accepted. Refines 0059 and 0154.

## Date

2026-11-28

## Context

Same-day snapshots can be minutes apart. A later draft could enter the earlier pair. A module rename lists its modules in the measures. The generic fake answer could claim a contradiction from the direction alone. The endpoints of a long comparison can hide a rise followed by a fall.

## Decision

Use the full decision time when available. Compare dates for day-only decisions. For module set changes, use the added and removed modules to find goals. The generic fake answer gives a low probability to every contradiction question. Include the merge dates of changes. For metric differences, show the values at the snapshots within the pair in date order. Include the series in the run fingerprint and in the answer key.

## Consequences

An earlier pair cannot use a future draft from the same day. A rename can use a goal that names either module. The call shows when a metric moved. Tests can supply an explicit contradiction.

## Alternatives rejected

Comparing every date at day precision admits future goals. Inferring a contradiction from direction alone does not check the stated goal. Pair endpoints alone cannot show which part of the period a change affected.
