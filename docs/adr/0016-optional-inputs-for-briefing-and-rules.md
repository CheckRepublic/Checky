# 0016. judgment is optional for briefing.persona, adr is optional for detector.rules

## Status
Accepted

## Date
2026-11-28

## Context
The concept catalogue lists `judgment` as a required input of `briefing.persona` and `adr` as a required input of `detector.rules`. The first needs a model. The second needs a decision file. Neither may block the run.

## Decision
- This is a deviation from the concept catalogue.
- `briefing.persona` declares `judgment` as optional. A briefing is built from the ranked findings even with no model.
- `detector.rules` declares `adr` as optional. Rules written in the configuration are checked even with no ADR.
- An optional input means: the thinker runs with what exists. When the input appears later, the input set changes and the thinker runs again (see 0009).
- A derived ADR does not cause a rule violation. Only a documented or confirmed one does. The deviation stays visible as a drift signal.

## Consequences
- The run works without a model and without ADRs.
- A required input that is missing still blocks the thinker for that frame.

## Alternatives rejected
Keeping both inputs required, as in the catalogue.
