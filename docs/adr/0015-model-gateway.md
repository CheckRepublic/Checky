# 0015. Model gateway with modes off, fake, live and a budget

## Status
Accepted. Refined by 0151 and 0316 and 0327.

## Date
2026-11-28

## Context
Paid models must be used in one place, with usage counted. Tests and runs without a key must work. Cost per analysis is part of the submission.

## Decision
- Thinkers call `ctx.models`, never an SDK. It wraps one gateway with two calls: `claude` (JSON that matches a schema) and `jev` (typed questions).
- Mode `off`: every call raises `ModelUnavailable`. The run is recorded as skipped, or as partial when it wrote something before its first call (0151).
- Mode `fake`: the thinker supplies a deterministic answer function. No cost. Tests and CI use it.
- Mode `live`: real services. The mode comes from `CHECKY_LLM_MODE` or `--llm`. Without either, live is chosen when a key is set, else off.
- Budget: a thinker has `budget_tokens`. When its run reaches it, `BudgetExceeded` stops the run and what was produced so far counts. The run is partial and goes on at the next invocation (0151). Money limits per vendor apply in live mode.
- Tokens, cost and model are stored per run.

## Consequences
- Thinkers must not catch `ModelUnavailable` or `BudgetExceeded`.
- The live gateway is a separate module and was not in the code read for this record.

## Alternatives rejected
None named in the build plan.
