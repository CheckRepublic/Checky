# 0053. Shape of a Claude request

## Status
Accepted

## Date
2026-11-28

## Context
The current Claude models reject several older parameters, think by default and can decline a request. The gateway must behave the same for Haiku 5.5, Sonnet 5.5 and Opus 5.5, directly and behind a proxy, and every cost must be predictable.

## Decision
- The official `anthropic` Python SDK makes the request. Base URL from `ANTHROPIC_BASE_URL`, key from `ANTHROPIC_API_KEY`. With `CHECKY_ANTHROPIC_AUTH=bearer` the key is passed as `auth_token`.
- A request has only `model`, `max_tokens`, `system`, `messages` and `output_config`. No `temperature`, `top_p`, `top_k`, no `thinking`, no tools.
- Default model: `CHECKY_CLAUDE_MODEL`, else `claude-haiku-5-5`. Effort: from the call, else `CHECKY_CLAUDE_EFFORT`, else not sent.
- Requests are not streamed. Timeout 120 seconds. The SDK keeps its two retries for rate limits and server errors.
- `stop_reason` is checked on every answer. `refusal` and `max_tokens` raise `ModelRefused` and are not tried again.
- The server-side refusal fallback to another model is not used.
- Errors: HTTP 400, 413 and 422 raise `ModelRefused`. Every other error answer, and a failed connection, raises `ModelUnavailable`. The error text is built from the status and the message of the service. Both keys are removed from it and the original exception is not chained.

## Consequences
- Thinking is on and its tokens count as output and against `max_tokens`. A small `max_tokens` with a high effort ends in `max_tokens`. The default of the interface is 2,000. Thinkers should set a low or medium effort for short answers.
- Without an effort value Haiku 5.5 and Opus 5.5 run at `medium`, Sonnet 5.5 at `high`.
- A refused request leaves the finding without a judgment. The finding stays with its facts.
- SDK version 2.14 sends an API key as `Authorization: Bearer` too, so the bearer switch changes nothing on the wire today. It stays, because it makes the intent explicit.
- An answer must arrive within 120 seconds. A long output would need streaming and is not supported.
- Checked live on 2026-11-28 with `claude-haiku-5-5`, effort `low`: 317 input tokens, 25 output tokens, 0.0000442 USD, 3.4 seconds.

## Alternatives rejected
- Refusal fallback (`fallbacks`): a beta feature that bills a second model at another price inside one call. That breaks the price-per-model cost gate, and a proxy may not pass it.
- Retry after `max_tokens` with a higher cap: doubles the cost without a decision of the thinker.
- Streaming: only needed for long outputs. The answers here are short JSON.
- Own HTTP calls: the SDK handles retries, errors and API versions.
