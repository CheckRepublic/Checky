# 0190. Knowledge islands need a year at the current path

## Status

Accepted. Refines 0040 and 0047.

## Date

2026-11-28

## Context

Ownership follows detected renames. A recently added or moved path can still have a short
observed history. A knowledge island also used the repository window start in its summary,
even when its first counted change came later.

## Decision

- Store the first observed change at the current path as `first_change` and the first counted
  change as `history_from` in the ownership row.
- Require at least 365 days since `first_change` before reporting a knowledge island.
- Use `history_from` in the summary and state that detected renames are followed.

## Consequences

A recent path can have an ownership row and a hotspot. It becomes eligible for a knowledge
island when there is enough history at that path. The summary gives the start of the counted history.

## Alternatives rejected

Counting only commits at the current path. That would discard earlier changes already linked by Git.
