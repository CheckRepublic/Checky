# 0132. A refused call counts in the usage of the run, and the live gateway names its models

## Status
Accepted. Refines 0015, 0050 and 0130. Refined by 0152 and 0153.

## Date
2026-11-28

## Context
Two gaps in the model gateway. First: a call that ends in `ModelRefused` was often paid for (a refusal, a stop at `max_tokens`, no valid JSON after one retry, a Jev answer that lacks an answer). The usage log had it, the token and cost sums of the run did not, so the cost per analysis on the board was too low (0050). Second: the input set of a model thinker holds the identity of the gateway (0130), but the live gateway returned only "live". A switch from one Claude model to another did not start a new run.

## Decision
- `ModelRefused` has an optional attribute `result`: a `ModelResult` with the model, the tokens and the cost of the attempts that were paid for. It is `None` when nothing was billed, for example an error answer (HTTP 400, 413, 422).
- The live gateway sets it. For Claude it is the sum over the attempts of the call. For Jev it is the usage of the answer, or the worst case when the usage could not be read, the same value the usage log gets.
- `ctx.models` adds this usage to the run before the exception goes on. The thinker may still catch `ModelRefused` per item. The refused call also counts against the token budget of the thinker.
- `LiveGateway.identity()` returns `live:<Claude model>:<effort>:<Jev model>` from its settings, for example `live:claude-haiku-5-5:low:jev-latest`. `default` stands for an effort that is not sent. The fake gateway returns `fake`.

## Consequences
- The sums of a run match the lines of the usage log for the same calls.
- Another default model, effort or Jev model starts the model thinkers again. The identity of a run names only the models of its thinker (0153). A model or effort that a thinker names in a single call is not part of the identity. Such a change needs a new thinker version.
- A call that ends in `ModelUnavailable` or `BudgetExceeded` after a paid attempt carries its cost too (0152).
- The versioned Jev id of an answer (`jev-1.14.0`) is not part of the identity, only the requested name.

## Alternatives rejected
- Return a result with a flag instead of raising: every thinker would have to check the flag.
- Read the usage log to fill the sums of a run: the log has no run id, and parallel runs share it.
- The base URL in the identity: a proxy serves the same models.
