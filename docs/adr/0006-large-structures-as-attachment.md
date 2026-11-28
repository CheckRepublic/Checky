# 0006. Large structures are one note with an attachment file

## Status
Accepted

## Date
2026-11-28

## Context
A dependency graph of one commit has many edges. One note per edge would flood the board and the relation table.

## Decision
- A large structure is one note. Its summary and payload stay small (modules, module edges, counts).
- The structure itself is the note's `attachment`. The write gate stores it as a gzip JSON file named by its content hash, in a folder next to the database (`<board>.att/`).
- The note keeps only the `attachment_hash`. The hash is part of the note id.
- A relation points into the attachment with a `selector`, for example an edge `module-a->module-b`.
- Only kinds with `export_attachment` write their attachment to the export.

## Consequences
- Edge-level evidence is possible without edge-level notes.
- The database stays small. Attachments are read on demand and cached in memory.

## Alternatives rejected
One note per edge.
