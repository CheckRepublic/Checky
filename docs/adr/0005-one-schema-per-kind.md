# 0005. One schema per kind, payloads that allow extra fields

## Status
Accepted

## Date
2026-11-28

## Context
Thinkers and views meet only through note kinds. The contract between them must be explicit. A thinker must still be able to add detail without a schema change.

## Decision
- Each kind has one pydantic payload model and a version in the registry `checky.kinds`.
- The registry also holds levels, time model, locator rule, export flags and the payload fields with model-written text.
- Payload models allow extra fields (`extra="allow"`).
- Fields named in a model are the contract. The write gate validates every payload and stores the validated form.
- Schemas live in `kinds/stage1.py` to `kinds/stage5.py`, grouped by build stage.

## Consequences
- A payload that does not match is refused and recorded in the run.
- Extra fields are kept, so detail can grow without a new version.
- A kind registered twice raises an error.

## Alternatives rejected
None named in the build plan.
