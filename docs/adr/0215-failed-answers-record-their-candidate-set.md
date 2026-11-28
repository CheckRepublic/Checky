# 0215. Failed answers record their candidate set

## Status

Accepted. Refines 0182.

## Date

2026-11-28

## Context

An identical refusal after a candidate was replaced had the same note ID. Its historical source
relations then named both the old and new candidate sets.

## Decision

Include a hash of the sorted candidate IDs in the failed answer. The hash changes the note ID when
the candidate set changes.

## Consequences

Each failed note has only the sources of its attempt. A retry with the same current candidates needs
no model calls.

## Alternatives rejected

Include the time of the attempt in the ID. Repeating the same work should give the same note.
