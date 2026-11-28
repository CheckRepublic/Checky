# 0036. Notes from the configuration hold always

## Status

Accepted

## Date

2026-11-28

## Context

`feed.config` runs in the repo frame, which has no commit date. Its notes (module map, rules,
personas, saved questions) do not belong to one commit. Thinkers must not read a clock.

## Decision

- All notes of `feed.config` get `valid_from` = the fixed start date (`ALWAYS`). This includes
  saved questions, although the kind `question` is an event.
- A saved question is a configuration entry with `saved: true` and a text. It gets the scope
  `repo:<name>`, and the persona `cto` when the entry names none.
- When the repo file names no personas, the shared ones of `config/personas.yaml` are used.
- The fingerprint is the content that becomes notes. A change of anything else in the repo file
  causes no run.

## Consequences

- The same configuration gives the same note ids on every board.
- A reader that weighs events by age must treat saved questions as standing, not as old.

## Alternatives rejected

- `valid_from` = date of the head snapshot: the id of a question would change with every commit.
- The run time as date: breaks the rule that a thinker reads no clock.
