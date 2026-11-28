# 0087. Claude returns the view spec as JSON text in one string field

## Status
Accepted. Refined by 0182 and 0216.

## Date
2026-11-28

## Context
The gateway asks Claude for JSON that matches a schema. The API reference for structured output lists `additionalProperties: false` as required for all objects and recursive schemas as not supported. A view spec nests blocks (Stack, Tabs) and has a free map in `where`. It cannot be written as such a schema.

## Decision
- The schema of the call is `{"view": string}`. The string holds the view spec as JSON text.
- The agent parses the text and checks it: `validate_view`, every named note id in the candidate list, 1 to 6 blocks on the top level, and the title against the write-gate rule for model text.
- On errors the model gets its last view and the list of errors once. After a second failure the
  thinker records a rejection and a failed answer note (0182). A malformed block reports a validation
  error so the other questions still get answers (0216).
- The system prompt is the same for every question: catalogue, query grammar, the exported kinds with their fields, the metric names read from the docstring of `MetricValue`, and the rules. The question and the candidates are in the user message.
- The user message gives each candidate as `{id, kind, level, frame, summary, subject}`, plus the snapshot and pair labels and `as_of`. `frame` and `subject` are additions to the task text: the model needs them to tell snapshots apart and to name modules.
- `max_tokens` is 4000. No effort is set, the gateway default applies.

## Consequences
- The schema is one object with one string field. It uses nothing the reference lists as unsupported.
- The shape of the spec is enforced by our check, not by the API. A malformed spec costs one retry.
- Not verified against the live API: no paid call was made.

## Alternatives rejected
- A flat schema with every prop optional and three unrolled levels: large, and `where` would need another shape than the documented one.
- A loose schema with free objects: it breaks the rule that every object closes its properties.
