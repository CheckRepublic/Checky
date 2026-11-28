# 0213. Query cutoffs use inclusive UTC instants

## Status

Accepted. Refines 0081, 0083 and 0183.

## Date

2026-11-28

## Context

A query ending on a date could keep that bound when the question ended at noon. Retrieval treated
the date as midnight.

## Decision

Use the same upper bound function to compare the query and question bounds and to retrieve
candidates. A date runs through the last instant of its UTC day. Keep the original text of the
earlier bound in the view.

## Consequences

A noon cutoff excludes the afternoon. A date cutoff includes the entire UTC day.

## Alternatives rejected

Compare date strings to decide which bound is earlier. A date is a prefix of every second on that
day.
