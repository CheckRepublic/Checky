# 0054. Jev through plain HTTP

## Status
Accepted

## Date
2026-11-28

## Context
The decision model Jev (TypeSafe System One) answers typed questions about a state. The CHECK24 proxy serves it under another path and other model names. The team says Jev is not deterministic.

## Decision
- One `httpx` POST to `TYPESAFE_BASE_URL` plus `CHECKY_JEV_PATH` (default `/v1/systemone`), header `Authorization: Bearer <TYPESAFE_API_KEY>`, body `{"model", "state", "questions"}`. Model from `CHECKY_JEV_MODEL`, else `jev-latest`.
- `state` and `questions` are sent as the thinker gives them. The gateway does not rewrite criteria.
- The result maps each question name to the full answer object of the service: `noul`, or `choice` or `score` with `confidence`, plus `probabilities` and `legend` when the service sends them.
- The gateway checks that every question has an answer of its type: a number for `noul`, `score` and `confidence`, and a `choice` that is one of the options. A missing or malformed answer raises `ModelRefused`.
- HTTP 429, 529 and 5xx are tried up to three times with a pause (the `retry-after` header, else 1 and 2 seconds). They are not billed. Other errors follow ADR 0053.
- Cost: input tokens from `usage.input_tokens` at the price in `config/models.yaml`. Output tokens are free.

## Consequences
- The direct API wants the levels of a `score` question as a list, and the options of a `choice` question as an object. A thinker must build them that way.
- The model name in the result is the versioned id from the answer, for example `jev-1.14.0`. The usage log keeps the requested name.
- Measured live on 2026-11-28 with one noul, one choice and one score question: 505 input tokens, 72 output tokens, 0.0000212 USD, 0.26 seconds.
- Measured: three calls with the same input gave different numbers. Noul 0.89, 0.90, 0.90. Score 1.81, 1.84, 1.77. Score confidence 0.78, 0.78, 0.75. The choice was the same each time. A thinker must not use a Jev number as part of a note id, and should round or use thresholds.
- Measured: the state is billed once per request, not once per question. The same state cost 1,156 input tokens with one question and 1,186 with three.
- The proxy path and the proxy model names are set by env only. Not tested, because no proxy key exists yet.

## Alternatives rejected
- The TypeSafe Python SDK: one more dependency for one POST.
- Return only the fields named in the gateway interface: the probabilities are useful evidence and cost nothing.
- Retry after a lost connection: the first request may have been billed, and the caller cannot tell.
