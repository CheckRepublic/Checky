# 0003. Levels E0 to E4, and a kind fixes time model and allowed levels

## Status
Accepted

## Date
2026-11-28

## Context
Notes range from raw observations to topics for a reader. The board must show how far a note is from the source. Each kind of note must also behave the same way everywhere.

## Decision
- Levels: E0 observation, E1 model, E2 signal, E3 insight, E4 topic.
- The level describes abstraction, not reading direction. `detector.rules` writes E2 and reads ADRs on E3.
- A kind is registered with its allowed levels and its time model. Example: `adr` allows E0 and E3.
- The write gate sets the level (the note's own, else the thinker's if allowed, else the first allowed one) and the time model from the kind.
- A level outside the kind's list is refused. Only E0 notes may carry a locator.

## Consequences
- A thinker cannot choose the time model of a note.
- Views can select by level, for example per persona.

## Alternatives rejected
None named in the build plan.
