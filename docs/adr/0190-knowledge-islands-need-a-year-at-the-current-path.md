# 0190. Knowledge islands need a year at the current path

## Status

Accepted. Refines 0040 and 0047. Superseded in part by 0274.

## Date

2026-11-28

## Context

Following renames with one path map gave different ownership counts when Git visited merged
branches in a different order. A knowledge island also used the repository window start in its
summary, even when its first counted change came later.

## Decision

- Count changes to the current path among the snapshot's ancestors, with renames treated as a
  delete and an add. Store the first counted date as `first_change` in the ownership row.
- Require at least 365 days since `first_change` before reporting a knowledge island.
- Use `first_change` in the summary and state that renames are not followed.

## Consequences

Ownership counts are independent of branch visit order and can be checked with `git log
--no-merges --no-renames --full-history` at the current path. A recent path can have an ownership
row and a hotspot. It becomes eligible for a knowledge island after a year at that path.

## Alternatives rejected

Following renames across each merge parent. This needs a separate history walk and includes old paths in the count.
