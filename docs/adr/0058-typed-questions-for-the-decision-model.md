# 0058. How the thinkers phrase typed questions for the decision model

## Status
Accepted. Refined by 0154 and 0175.

## Date
2026-11-28

## Context
Three thinkers ask Jev through `ctx.models.jev`. The gateway passes the questions on as they are. The public description of the service (docs.typesafe.ai, read on 2026-11-28) gives the shapes: a `noul` question takes criteria `{"true", "false"}`, a `choice` question a map from option to description, a `score` question an ordered list of level descriptions. A score answer counts the levels from 0.

## Decision
- `state` is one compact JSON text with sorted keys, built with `canonical`. Long lists and texts are cut first.
- `triage.finding` asks two questions in one call: `plausible` (noul) and `severity` (score with five levels, from cosmetic to critical). The note stores `severity_score` as the answer plus 1, so it reads 1 to 5.
- `relate.adr` asks one `choice` question. The options with their descriptions are constants in the module. `classify.drift` asks `noul` questions, one per change and per decision (0154).
- An answer that names no known option is recorded with `ctx.reject`. No note or relation is written for it.
- The fake answers are built from the input alone: triage from the severity factor of the ranking, drift from the direction of the item and the context found, decisions from shared modules.

## Consequences
- The live gateway must pass `criteria` on unchanged, as a list for `score`.
- Jev may answer differently for the same input. The keep rule (0055) means it is asked once per input.

## Alternatives rejected
- A separate call per question: twice the input tokens for the same state.
- A score scale as a map "1" to "5": the service takes an ordered list.
