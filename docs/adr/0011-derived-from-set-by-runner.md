# 0011. derived_from is set by the runner from the inputs

## Status
Accepted

## Date
2026-11-28

## Context
Every note from E1 up must say what it came from. Thinkers should not have to write this by hand, and they must not forget it.

## Decision
- When a thinker emits a note from E1 up, the run context adds `derived_from` relations to the notes the run used as input.
- A thinker may name its sources itself. Then only those are used.
- Large input kinds: a kind with more than 50 input notes is not used as source by default. It counts only when the thinker names it. If all input kinds are large, all of them are the source.
- The write gate refuses a note from E1 up that has no `derived_from` relation.

## Consequences
- A finding can be followed down to its observations without manual work.
- A thinker that reads thousands of commits does not create thousands of relations unless it says so.
- The export keeps a count instead of the links for notes with more than 50 sources (see 0020).

## Alternatives rejected
None named in the build plan.
