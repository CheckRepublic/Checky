# 0226. An effort per thinker in the model config

## Status

Accepted. Extends 0053 and 0153.

## Date

2026-11-28

## Context

The team wanted the analysis of Artemis again with Opus 5.5 at effort `xhigh` for every thinker that calls
Claude, to compare it with the analysis by Sonnet and Haiku. Three things stood in the way:

- `judge.finding` names the effort `low` in its call, and the effort of a call won over `CHECKY_CLAUDE_EFFORT`
  (0053). So no setting could raise it.
- The effort from the environment is part of the model identity of every model thinker, also of the ones that
  ask Jev. A changed effort would have run all of them again, with new Jev answers under the judgments. The
  comparison would then show two changes at once.
- Thinkers ask for 2,000 to 8,000 output tokens, and the client waits 120 seconds. At `xhigh` the model thinks
  long, thinking counts as output, and a cut answer is paid for and lost.

## Decision

- `config/models.yaml` gets a section `claude_efforts`: one effort per thinker id, next to `claude_models`.
  A line there wins over the effort of the call. Without a line nothing changes: the effort of the call, else
  `CHECKY_CLAUDE_EFFORT`, else none.
- The model identity of a thinker names its own effort. A line for one thinker runs that thinker again and
  no other.
- At the efforts `xhigh` and `max` a request gets at least 32,000 output tokens and 900 seconds. The spending
  limit reserves the worst case of that request as before, 0.64 USD of output for Opus 5.5.
- The section is empty in the repository. A run with other models uses a copy of `config/` and `CHECKY_CONFIG`.

## Consequences

- The models and efforts of the repository stay the ones of 0196. An analysis with other models is a matter
  of configuration and is recorded with each run in `models`.
- Going back to the first config selects the earlier runs again and asks nothing (0153).
- A request at a deep effort can hold the board for several minutes. The dashboard waits a fixed time for
  `checky ask`, so a deep effort for `answer.agent` fits a batch run and not the Ask page.
- Not done: streaming. A request without streaming and with a long timeout can lose its connection on a
  network that drops idle connections. Then its worst case counts as spent and it is tried again.
