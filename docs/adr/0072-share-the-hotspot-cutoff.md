# 0072. Share the hotspot cutoff

## Status

Accepted. Refined by 0273.

## Date

2026-11-28

## Context

The untested detector and the cohort report both need the top hotspot files in a snapshot.

## Decision

Interpolate the configured percentile over the sorted scores of the whole `file.hotspot` table. Include every file at or above that value. Keep name matches in `by_name` and use `file_tests` for direct references from the graph.

## Consequences

Ties at the cutoff stay in the group. A name match provides context for an untested hotspot finding.

## Alternatives rejected

Filtering out directly referenced files before calculating the cutoff would give the two thinkers different hotspot groups.
