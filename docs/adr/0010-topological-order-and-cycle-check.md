# 0010. Fixed topological order and the cycle check

## Status
Accepted

## Date
2026-11-28

## Context
Thinkers do not know each other. Their order must follow from the kinds they read and write. The order must be the same on every run.

## Decision
- The runner builds a graph: thinker A before thinker B if A produces a kind that B consumes.
- The order is topological. Ties are broken by thinker id.
- The catalogue is checked before any run. The run does not start if a thinker produces or consumes an unknown kind, if a required kind has no writer, or if the kinds form a cycle. The error names the thinkers involved.
- Optional inputs create an edge when a writer exists. A missing writer is allowed.
- `checky catalog` prints the thinkers in run order and runs the same check.

## Consequences
- The run order does not depend on file names or discovery order.
- A design that needs a cycle must be changed before it can run.

## Alternatives rejected
None named in the build plan.
