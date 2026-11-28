# 0153. The Claude model is chosen per thinker, and the identity of a run names only its own models

## Status
Accepted. Refines 0051, 0130, 0132 and 0136.

## Date
2026-11-28

## Context
All thinkers used one Claude model (`CHECKY_CLAUDE_MODEL`). A judgment may be worth a larger model while a topic title is not. The model identity `live:<Claude model>:<effort>:<Jev model>` was one value for the whole gateway (0132), so another model for one thinker would have run every model thinker again.

## Decision
- `config/models.yaml` has the section `claude_models`: `default` and one line per thinker id. The live gateway reads the model of a call from the thinker id, which it gets as the `purpose` of the call. A model that a thinker names in a call still wins.
- `CHECKY_CLAUDE_MODEL` overrides the whole section: one model for every thinker.
- `ModelGateway.identity_for(thinker id)` is the identity as far as it affects one thinker: the mode, the Claude model this thinker gets, the effort and the Jev model. The runner hashes it into the input set of a run and records it in the column `models`. `ctx.models.identity` holds the same value, so the keep key of a note (0055) and the lookup of `relate.adr` (0136) use it too.
- `ModelGateway.identity()` stays as a description of the whole gateway. It lists a thinker with another model than the default.

## Consequences
- Another model for `judge.finding` runs only `judge.finding` again. A switch back selects the earlier run again and asks nothing.
- A thinker that asks only Jev still runs again when the default Claude model changes. Its keep rule then finds nothing, because the key holds the identity too.
- A line for a thinker id that does not exist has no effect.
- The usage log and `checky usage` show the model per thinker. `checky usage` prints the models of the next run.

## Alternatives rejected
- A model argument in each thinker: the choice would be in code and not part of the identity.
- One environment variable per thinker: seven variables for something that belongs in the configuration.
- Keep one identity for the gateway and rely on the keep rule: a thinker with one call per frame has no cheap second run.
