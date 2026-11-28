# 0152. One reservation covers one request, and every retry is a request of the gateway

## Status
Accepted. Refines 0050 and 0132.

## Date
2026-11-28

## Context
A review found three ways in which real spending could pass what the usage log counts, or the board could state less than was spent.
First: the Anthropic SDK client sent a request up to two more times after a timeout or a 5xx answer, inside one reservation. When the first request was processed after all and a retry succeeded, two requests were billed and one was logged (0050 named this as a consequence).
Second: the usage of a Claude answer was read after the code that charges the reservation. An answer with unreadable usage raised an error there, and the reservation was settled at zero.
Third: `ModelRefused` carried the cost of its paid attempts to the run (0132), but `BudgetExceeded` and `ModelUnavailable` did not. A paid attempt with invalid JSON, followed by a budget stop before the retry, was missing in the run.

## Decision
- The SDK client is built with `max_retries=0`. One reservation covers one request that is sent once.
- The gateway sends a Claude request again itself, at most three tries (`CLAUDE_ATTEMPTS`): after an error answer 408, 409, 429 or 5xx (not billed, cost 0), after a connection that failed before the request was sent (cost 0), and after a request that was sent and got no answer. Every try has its own reservation and its own line in the usage log. The wait is `retry-after` when the service names one, else 1 and 2 seconds, at most 60.
- A request that was sent and got no answer keeps its worst case as spent, in the log (status `unknown`) and in the result of the call. A later try that succeeds adds its measured cost.
- After an answer arrived, the reserved amount stays charged until the usage is read and valid (four token counts, whole numbers, not negative). Then the measured cost replaces it. An answer without valid usage is logged with its worst case and status `usage_unreadable`, and the call ends in `ModelRefused`, as for Jev.
- The three exceptions of the gateway share the base `ModelError` with the attribute `result`. The live gateway sets it whenever an attempt of the call was paid or counted with its worst case, also for a Jev request that was lost. `ctx.models` adds it to the run for all three.
- The answer to an error status is unchanged: 400, 413 and 422 refuse the request, every other status that is not tried again means the service cannot be used.

## Consequences
- The sum of the log is never below what the provider can bill, as far as one request is one bill. A timeout that the service never processed is counted too high by one worst case.
- The token and cost sums of a run match the lines of the usage log for its calls, whatever ended a call.
- Three timeouts of one request take up to six minutes and three worst cases before the run stops.
- `checky usage` counts requests. It names how many count with their worst case and how many were not billed.
- Jev is unchanged: its requests are tried again only after an error answer, inside one reservation, because an error answer is not billed. A Jev timeout is not tried again.

## Alternatives rejected
- Keep the retries of the SDK and reserve three worst cases up front: the limit would stop work three times too early in the normal case.
- Use the answer of a response without readable usage and count the worst case: a response that lacks its usage is damaged, and its text may be too.
- No retry after a timeout: one slow answer would end the run of a thinker.
- An idempotency key so that a repeated request is billed once: the Messages API documents no such key.
