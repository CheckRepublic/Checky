# 0052. Structured output with an own schema check

## Status
Accepted

## Date
2026-11-28

## Context
A model thinker needs JSON that matches a schema. The Claude API can constrain the output through `output_config.format`. It is not known whether the CHECK24 proxy passes this parameter. The write gate must never see JSON that breaks the schema.

## Decision
- The gateway sends the schema as `output_config.format` of type `json_schema`. It first passes the schema through `anthropic.transform_schema` of the SDK. That sets `additionalProperties: false` on every object and moves constraints the API does not support (for example `minimum`, `maxLength`) into the description.
- When the endpoint answers HTTP 400 and the message names `output_config`, the gateway sends the request once more without `output_config` and with the schema written into the prompt. This is decided per call, not remembered.
- In every case the gateway parses the answer and checks it against the original schema with `checky.llm.schema.validate`. The parser accepts text around one JSON object, for example a code fence.
- When the answer is not valid, the gateway asks once more and adds the problem to the prompt. A second invalid answer raises `ModelRefused`. Both requests are paid and logged, and the result carries the tokens of both.
- `validate` is a small own function. It covers type, enum, const, properties, required, additionalProperties, items, minItems, maxItems, minimum, maximum, minLength, maxLength, anyOf, oneOf, allOf and local `$ref`.

## Consequences
- No new dependency.
- Keywords outside the list above are ignored by the check. `oneOf` is checked like `anyOf`.
- A schema node without `type`, `enum`, `const` or `anyOf` makes `transform_schema` raise `ValueError` before any request. The thinker run fails and shows the error.
- With the schema in the prompt, `effort` is not sent, because it lives in `output_config` too.
- At an endpoint that rejects `output_config`, every call makes one extra request that is refused at once and costs nothing.
- Checked live on 2026-11-28: `claude-haiku-5-5` at Anthropic accepts `output_config.format` and answered with valid JSON on the first try.

## Alternatives rejected
- The dependency `jsonschema`: complete, but the note schemas use a small subset and one more package is one more thing to install.
- `client.messages.parse` with Pydantic models: the gateway interface takes plain JSON schemas.
- Remember the rejection for later calls: one thinker with a schema the API rejects would switch all other thinkers to the weaker prompt mode.
- A forced tool call to get JSON: not accepted by Sonnet 5.5 and Opus 5.5.
