# 0205. Keep unresolved API paths as coverage notes

## Status

Accepted. Refines 0158 and 0188.

## Date

2026-11-28

## Context

Two identical API surfaces can both have unresolved paths. The coverage note counted as a difference even then.

## Decision

Keep the note and the notice under the endpoint table. Omit the note from difference totals, ranked differences, verdicts, and changepoints. If the pair has no measured differences, say so. State that an empty endpoint comparison covers paths that were resolved.

## Consequences

The notice explains what the comparison left out. Difference counts reflect the entries that could be compared.

## Alternatives rejected

Dropping the note hides a gap in coverage.
