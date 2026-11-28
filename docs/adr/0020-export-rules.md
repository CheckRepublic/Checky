# 0020. Export rules: current notes, closure over relations, counts for mass sources

## Status
Accepted. Refined by 0137.

## Date
2026-11-28

## Context
The export must be small enough for a repository and complete enough that every click in the dashboard has a target.

## Decision
- Start with the current notes (see 0012) of all kinds that are marked for export. Kinds with `export=False` (for example `git.commit`) are not exported on their own.
- Add the closure: every note that a selected note points to by a relation, and so on. A kind that is not exported appears only this way.
- Mass sources: when a note has more than 50 `derived_from` relations, targets of non-exported kinds are left out. The note gets `omitted_sources`, a count per kind.
- Add relations between selected notes that belong to current runs.
- Attachments are written only for kinds with `export_attachment`, as `attachments/<note_id>.json`.
- The manifest lists snapshots, pairs, counts per kind, every run with tokens and cost, totals per thinker and model, and the import resolution.

## Consequences
- A finding links down to its code spans. Thousands of commits are not listed one by one.
- Token use and cost per analysis come from the manifest.

## Alternatives rejected
Exporting the whole board.
