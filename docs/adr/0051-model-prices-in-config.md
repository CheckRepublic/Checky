# 0051. Model prices in config/models.yaml

## Status
Accepted. Refined by 0153.

## Date
2026-11-28

## Context
The cost of a call is tokens times price. Prices differ per model and per endpoint (direct or the CHECK24 proxy). A model with an unknown price must not make the budget gate blind.

## Decision
- `config/models.yaml` holds prices in USD per 1M tokens, grouped in price sets. Env `CHECKY_PRICES` picks the set: `direct` (default) or `check24`.
- Direct prices: Claude Haiku 5.5 0.10 in / 0.50 out, Claude Sonnet 5.5 2 / 10, Claude Opus 5.5 4 / 20, Jev 0.042 in, output free.
- Haiku 5.5 has a second rate for prompts above 100,000 tokens: 0.50 / 2.50. The file carries it as `long_from`, `long_input`, `long_output`.
- Cache tokens: a read costs 0.1 times the input price, a write 1.25 times. The gateway does not ask for caching. The factors only matter when an endpoint reports cache tokens.
- A model id uses the longest key it starts with, so `jev` covers `jev-latest`, `jev-1.14.0` and `jev-1.13`.
- A model without a price is not called. The gateway raises `ModelUnavailable` before any request.
- The reported input token count is the sum of uncached, cache-read and cache-write tokens.

## Consequences
- The Jev price was read from docs.typesafe.ai/models on 2026-11-28 (0.042 USD per 1M input tokens for Jev 1.13 and 1.14). The build plan had 0.05 as the proxy price. That value is in the set `check24`.
- The Claude prices match the reference of the Anthropic SDK guide used for this build, including the Haiku long-prompt rate that the build plan did not name.
- The long-prompt rate of the proxy is not published. The set `check24` assumes five times the base rate, as at Anthropic.
- Sonnet 5.5 and Opus 5.5 cache reads cost less than 0.1 times the input price. The single factor overestimates them. That is the safe side.
- A switch to the proxy needs `CHECKY_PRICES=check24`, or Haiku calls are counted 15 to 17% too low.

## Alternatives rejected
- Prices in code: a price change would need a code change.
- A default price for unknown models: a wrong guess makes the limit wrong without a sign.
- Prices from the API response: neither service returns a price.
