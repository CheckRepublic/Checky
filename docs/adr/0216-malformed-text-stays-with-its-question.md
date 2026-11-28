# 0216. Malformed text stays with its question

## Status

Accepted. Refines 0080 and 0087.

## Date

2026-11-28

## Context

A Text block with a numeric notes field raised an exception after the shape check. The run lost
answers it had already built.

## Decision

Read Text note IDs only when the field is a list. Report a bad shape through normal validation and
retry that question once.

## Consequences

If both views are invalid, the run keeps the other answers and records the failed question.

## Alternatives rejected

Catch exceptions around the whole batch. That would still lose finished questions.
