# 0001. Blackboard as a graph of notes in SQLite

## Status
Accepted

## Date
2026-11-28

## Context
Every statement in the dashboard must lead back to a line of code. Feeders and thinkers work in many steps. They need one shared place where each result says what it was derived from.

## Decision
- One board per repository: a graph of notes and typed relations in SQLite.
- Three tables: `notes`, `relations`, `runs`.
- A subject index `note_subjects` (type, ref) and an FTS5 table `notes_fts` over the summary.
- One envelope for all content. Only the payload differs per kind.
- Relation types: `derived_from`, `evidence`, `supersedes`, `patches`, `violates`, `relates_to`, `answers`.

## Consequences
- The way from a finding to the code is a walk over relations.
- Exact lookup by kind, frame, subject and time uses indexes. Text search uses FTS5.
- The file runs in WAL mode. One file per repository keeps boards apart.

## Alternatives rejected
None named in the build plan.
