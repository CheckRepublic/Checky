# 0050. Usage log with reservations as the budget gate

## Status
Accepted. Refined by 0132 and 0152.

## Date
2026-11-28

## Context
The project has a fixed budget per provider (50 USD Anthropic, 10 USD TypeSafe). Several runs can call models at the same time, each in its own process. A limit that only looks at finished calls lets parallel calls cross it together. The board stores cost per run, but a run that is refused or killed leaves no cost there.

## Decision
- The usage log (`CHECKY_USAGE_LOG`, default `<data dir>/llm-usage.jsonl`) is the only source for what was spent. One JSON line per paid request: timestamp, provider, model, purpose, input_tokens, output_tokens, cost_usd, cache_read_tokens, cache_write_tokens, status, seconds. No prompt text, no key, no header.
- The limit is 90% of `CHECKY_BUDGET_ANTHROPIC_USD` or `CHECKY_BUDGET_TYPESAFE_USD`.
- Before a request the gateway takes an exclusive `fcntl.flock` on the log, sums the logged cost and the open reservations of the provider, and raises `BudgetExceeded` when the sum is at or above the limit, or when the sum plus the worst case of this request is above it. Otherwise it writes a reservation with the worst case to `<log>.open`, still under the lock.
- Worst case: the size of the request in bytes plus 1,000 as the input token count (a token is at least one byte), plus `max_tokens` as output, at the price of the model.
- After the request the gateway appends the line with the real cost and removes the reservation, again under the lock. The lock is not held while the request runs.
- Every answer with usage is logged, also a refusal, a stop at `max_tokens` and an answer that fails the schema.
- An error answer (HTTP 4xx, 5xx) is logged with cost 0. A connection that failed before the request was sent is logged with cost 0. A request that was sent and then lost or interrupted is logged with its worst case and status `unknown`.

## Consequences
- Parallel processes and threads cannot cross the limit together. Checked with 12 threads in the tests and with 8 processes by hand.
- A process that is killed during a request leaves its reservation in `<log>.open`. It keeps counting as spent. Delete the file when no run is active.
- The byte bound was about three times the real input in the measured calls, so the last cents below the limit stay unused.
- The log has no reset. For a daily budget, point `CHECKY_USAGE_LOG` at a new file each day.
- The SDK client makes no retries. The gateway sends a request again itself, each try with its own reservation, and a request without an answer keeps its worst case (0152).
- The token and cost sums of a run on the board contain a call that ended in `ModelRefused` after a paid attempt (0132). So does a call that ended in `ModelUnavailable` or `BudgetExceeded` after a paid or lost attempt (0152).

## Alternatives rejected
- Hold the lock during the request: correct, but all model calls of all processes would run one after the other.
- Check only finished calls: parallel calls cross the limit together.
- Reservation lines inside the log itself: a reader that sums `cost_usd` would count a call twice.
- A token count from the `count_tokens` endpoint as input estimate: one more round trip per call, and a proxy may not offer it.
