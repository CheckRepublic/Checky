# 0013. The write gate and its checks for model output

## Status
Accepted. Refined by 0180.

## Date
2026-11-28

## Context
Model text can name a file, a pull request or a commit that does not exist. Every cited fact must be real. Nothing may reach the board without a check.

## Decision
- All writes pass the gate. A refused note or relation is listed in the run record and not written.
- Every note: known kind, allowed level, non-empty summary, subject list of `{type, ref}`, known status, `valid_from`, payload matching the schema, locator only on E0.
- Every relation: known type, and both ends on the board or in the same batch.
- Model output (types `llm` and `decision_model`) needs an evidence pack. Each cited note must be in the pack. A quote must occur word for word in that note.
- Every PR number (`#123`), commit hash (7 to 40 hex characters) and back-ticked name in the model text must be in the pack, by type: a pull request among the pull requests, a commit among the commits, a name in the text of the notes without the free text of pull requests and changes (0180). An `evidence` relation must point inside the pack.
- A refused statement leaves the finding with its facts.

## Consequences
- Measurement, interpretation and suggestion can be shown apart.
- A model cannot add a fact that the pack does not contain.

## Alternatives rejected
None named in the build plan.
