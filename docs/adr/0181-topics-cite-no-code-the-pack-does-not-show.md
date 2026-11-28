# 0181. A topic cites no code that its pack does not show

## Status

Accepted. Refines 0122.

## Date

2026-11-28

## Context

A topic with valid members could publish an invented place in plain prose: "InvoiceMailer fails at
src/ghost.py:99" passed, because only back-ticked names were checked. And on a snapshot that is not the
newest, the pack held decisions that were taken later.

## Decision

- Besides the check of the gate (0180) topic.cluster runs `check_code_mentions` on title and description:
  a file with a line needs a place of the pack (`path` with `start` and `end`, or `line`) that covers the line;
  a file path and a name that only code has (a capital inside the word, an underscore, "name()") must occur in
  the pack, with or without back-ticks. A word with a capital at the start only is not such a name.
- The prompt asks for modules and kinds of problems, not code.
- On a snapshot that is not the newest, decisions dated after the snapshot are left out of the pack.

## Consequences

Topics stay at the level of modules and risks. A product name with an inner capital ("GitHub") is refused
unless the pack has it. That is the price for catching invented class names.

## Alternatives rejected

Checking only back-ticked names: the reported case passed exactly so.
