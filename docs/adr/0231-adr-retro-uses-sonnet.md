# 0231. adr.retro uses Sonnet

## Status
Accepted. Extends 0196. Not measured yet.

## Date
2026-11-28

## Context
A draft now has to tell the choices of a window apart and to read whole pull request texts (0230). Haiku wrote the three drafts in `results/`, and two of them sum up a period.

## Decision
`config/models.yaml` names `claude-sonnet-5-5` for `adr.retro`.

## Consequences
- At most ten calls per repository (four changepoints, six changes), each about twenty times the price of a Haiku call.
- The three analyses in `results/` are older than this record: Haiku wrote their drafts. A new run asks again, because the model is part of the input.
- No run with a live model backs this choice yet. Compare the drafts of both models on Artemis, as 0196 did for the judgments, and set the line back when Haiku does as well.

## Alternatives rejected
- Keep Haiku until a measurement: the task changed in the same step, so the old drafts say little about either model.
