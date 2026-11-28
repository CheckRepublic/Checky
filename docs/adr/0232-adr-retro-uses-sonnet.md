# 0232. adr.retro uses Sonnet

## Status
Accepted. Extends 0196. Not measured yet.

## Date
2026-11-28

## Context
A draft now has to tell the choices of a window apart and to read whole pull request texts (0231). The drafts Haiku wrote for `results/` summed up a period in two of three cases. `results/` now holds two Artemis drafts by Opus at effort `xhigh` (from `deploy/models.yaml`) and one Kafka draft by Haiku.

## Decision
`config/models.yaml` names `claude-sonnet-5-5` for `adr.retro`. `deploy/models.yaml` names it too, without an effort line: the watcher on the server builds the whole record of decisions (0261 to 0263), and that build-up was measured with Sonnet only, 290 drafts of Artemis for 5.65 USD. Opus at effort `xhigh` would cost a multiple. The judgments, the topics and the answers on the server stay with Opus.

## Consequences
- At most ten occasions per repository (four changepoints, six changes). Each is asked once, and once more when a check refuses the answer. A call costs about twenty times a Haiku call.
- The three analyses in `results/` are older than this record. A new run asks again, because the model and the thinker version are part of the input.
- No run with a live model backs this choice yet. Compare the drafts of both models on Artemis, as 0196 did for the judgments, and set the line back when Haiku does as well.

## Alternatives rejected
- Keep Haiku until a measurement: the task changed in the same step, so the old drafts say little about either model.
