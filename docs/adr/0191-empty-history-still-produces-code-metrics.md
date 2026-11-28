# 0191. Empty history still produces code metrics

## Status

Accepted. Refines 0040.

## Date

2026-11-28

## Context

If all commits are older than the configured start date, the board has a snapshot and parsed
code but no commit notes. A required commit input prevented both the empty history notes and
code metrics from being written.

## Decision

Require the snapshot and accept zero commit notes. The snapshot is the source for an empty
churn note.

## Consequences

An empty history gives empty churn, co-change and ownership tables. Line counts and complexity
still come from parsed code, and churn per file is zero.

## Alternatives rejected

Writing a synthetic commit note. The snapshot is already available and describes the code.
