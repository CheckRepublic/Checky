# 0004. Three time models, decay computed when reading

## Status
Accepted

## Date
2026-11-28

## Context
Some notes lose value with time (commits, CI runs). Some hold until a newer version appears (graphs, metrics, findings). Some hold until replaced (decisions, rules). Drift needs the old versions.

## Decision
- `event`: relevance falls with a half-life per kind. Examples: `git.commit` 180 days, `ci.run` 30, `question` 90.
- `state`: valid from a commit until the next version. Old versions stay for the drift view.
- `decision`: does not decay. The status counts: accepted, superseded or violated.
- Decay is a read function in `board/relevance.py`: relevance = weight of the kind x 0.5 ^ (age / half-life). Every query names `as_of`.
- States and decisions keep their full weight. A note counts 0 when it is superseded or rejected, not yet valid at `as_of`, or past its `valid_to` (not for events).
- Nothing is deleted or changed when a note ages.

## Consequences
- The same board and the same `as_of` give the same answer.
- Kind specs carry `half_life_days` and `weight`.

## Alternatives rejected
None named in the build plan. Deleting old notes is excluded: nothing is deleted.
