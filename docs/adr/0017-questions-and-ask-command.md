# 0017. Saved questions from configuration, typed questions from the command line

## Status
Accepted

## Date
2026-11-28

## Context
Readers ask questions. Some are asked again after every run. Some are typed once. The dashboard needs a way to pass a typed question on.

## Decision
- A question is a note of kind `question` (E0, event, half-life 90 days).
- Saved questions are listed in the repository configuration. The configuration feeder writes them as `question` notes.
- Typed questions are written by the command `checky ask`.
- The dashboard calls `checky ask` as a command. There is no server of its own.
- A question always has the form: `persona`, `scope`, `as_of`, `text` (null for the implicit question of the role), `intent`.

## Consequences
- One process less in the demo.
- The command line has `run`, `export`, `catalog` and `status` so far. Extra commands register from `checky/commands/`. `ask` is not in the code read for this record.

## Alternatives rejected
A server for the dashboard to call.
