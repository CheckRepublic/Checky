# 0009. Exactly one run per input set, recorded in runs, no cache

## Status
Accepted. Refined by 0151, 0316 and 0330.

## Date
2026-11-28

## Context
Runs must be repeatable and must not repeat work. Results must change when the input, the thinker or the configuration changes. A model call must not be paid twice for the same input.

## Decision
- The input hash covers thinker id, version, frame key, the sorted ids of all input notes and the fingerprint.
- The fingerprint is anything else that changes the result: the configuration, or for a feeder the state of its source.
- A run id is derived from the same data. The `runs` table holds one row per run with status, tokens, cost, model, output ids and refused notes.
- A thinker runs only if no run with status `done` exists for the same hash. A new thinker version counts as a new input.
- There is no separate cache. The board is the memory.

## Consequences
- Runs with status `failed`, `skipped` or `partial` (0151) are tried again in the next call. One failing thinker does not stop the others.
- One call repeats passes until no thinker has a new input, at most ten.

## Alternatives rejected
A result cache outside the board.
