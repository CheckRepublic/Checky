# 0161. Ask admission and replaced evidence

## Status

Accepted. Refines 0108. Refined by 0290 (four questions per repository at once).

## Date

2026-11-28

## Context

The server action can spawn concurrent questions for the same repository. An answer can also remain
current after evidence cited in the answer has been replaced.

## Decision

- Each dashboard server process allows one ask per repository at a time. It checks before starting the
  command. Starts are at least 3000 ms apart by default, configurable via CHECKY_ASK_MIN_INTERVAL_MS.
- The page labels usage as the total for the ask run, which can also rebuild earlier answers.
- The page lists and links the replaced notes the answer cites, once per note, including a
  literal query ID (0219). The answer renderer
  shows replaced findings in their original positions with a label and a link to the historical note.

## Consequences

Different repositories can accept questions independently. Other views and query blocks keep reading
current notes.

## Alternatives rejected

A queue on the dashboard would keep requests open while the user waits to submit another question.
