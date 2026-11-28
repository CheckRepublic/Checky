# 0204. Give drift verdicts timing and rename context

## Status

Accepted. Refines 0059 and 0154.

## Date

2026-11-28

## Context

Same-day snapshots can be minutes apart. A later draft could enter the earlier pair. A module rename lists its modules in the measures. The generic fake answer could claim a contradiction from the direction alone. The endpoints of a long comparison can hide a rise followed by a fall.

## Decision

Compare decision timestamps when both sides give a time (0113). Compare by day for day-only decisions. For module set changes, use the added and removed modules to find goals. The generic fake answer gives a low probability to every contradiction question. Include the merge dates of changes. For metric differences, slice the ordered snapshots at the two commits of the pair, including both ends. Include the series in the run fingerprint and in the answer key.

## Consequences

An earlier pair cannot use a future decision from the same day when its time is known. A rename can use a goal that names either module. The call shows when a metric moved. A snapshot after the pair stays out even if it has the same timestamp as the endpoint. Tests can supply an explicit contradiction.

## Alternatives rejected

Comparing every date at day precision admits future goals. Inferring a contradiction from direction alone does not check the stated goal. Pair endpoints alone cannot show which part of the period a change affected.
