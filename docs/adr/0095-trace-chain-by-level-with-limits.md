# 0095. Trace chain by level with limits

## Status
Accepted

## Date
2026-11-28

## Context
The note page shows where a note comes from. The relations `derived_from` and `evidence` form a graph, and a note on E1 can have thousands of sources, for example a churn model built from every commit. A level states how abstract a note is. It does not fix the reading direction: a detector on E2 can read a decision on E3.

## Decision
`traceChain` walks `derived_from` and `evidence` breadth first from a note towards its sources and stops at E0. `traceDependents` walks the same relations the other way. Both return the notes grouped by level, highest level first. Each note keeps the relations that led to it, with type and selector. The page draws one ladder: the notes built on the note, the note itself, then its sources down to E0.

The walk follows at most 24 neighbours per note and 300 notes in total. The result states how many were left out, and the page says so. Other relation types (`supersedes`, `patches`, `violates`, `relates_to`, `answers`) are listed in a separate table.

## Consequences
- The page stays readable and fast for notes with very many sources.
- A layer can sit above the start note when a note reads a higher level. The ladder shows this as it is.
- With the limits, the page may not show every source. The full list is in `relations.json`.
- Sources that the exporter left out (record 0020) are shown as a count per kind on the card of the note.

## Alternatives rejected
- Group by distance from the start note: hides the level structure that the product explains.
- No limits: one model note would render thousands of cards.
- A drawn node-link graph: harder to read than a ladder for a chain that is mostly a tree.
