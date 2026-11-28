# 0219. Ask links replaced query citations

## Status

Accepted. Extends 0161 and 0183.

## Date

2026-11-28

## Context

A query can name a note by ID. When that note was replaced, the query stopped showing it and the
answer had no historical link.

## Decision

Collect string IDs from literal query filters along with the explicit note props in the answer. Show
a historical link for each replaced note, once per ID.

## Consequences

A reader can follow a replaced query citation even when the query returns no rows.

## Alternatives rejected

Make the query include replaced notes. Other views depend on queries returning current notes only.
