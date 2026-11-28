# 0057. What goes into the evidence pack of a judgment

## Status
Accepted. Refined by 0176, 0177 and 0178.

## Date
2026-11-28

## Context
`judge.finding` must send enough for a sound judgment and nothing it cannot check afterwards. The write gate checks a judgment against the pack.

## Decision
- The pack of one finding, in this order: the ranked note, the candidate, the `code.span` notes the candidate points to with `evidence` relations (in the order of the candidate's locations), the dependency graph note the candidate points to, the triage note, and the drift verdicts whose drift item shares a module with the finding (largest magnitude first).
- The model sees each note as `{id, kind, quotable, payload}` (0178). A span text is cut to 60 lines. The graph note goes in with an empty payload and its selectors as pointers. Attachments are never read.
- The gate gets the ids of all pack notes and checks against the full notes. The model can only name what it saw, and what it saw is a part of what the gate searches.
- `derived_from` of a judgment: the ranked note, the candidate and the spans of the pack. `evidence` relations: the notes the model cited.
- `payload.finding` is always the id of the candidate. An answer that names another finding is refused (0176).
- The request is one JSON text: `{"finding": <id>, "pack": [...]}`. The answer schema uses only what structured output supports: every object closed, every field required, `quote` as string or null.

## Consequences
- A judgment can cite the graph, the triage or a drift verdict, not only code.
- Only spans that are current input of the run are used. A relation to a span of an older run is ignored.

## Alternatives rejected
- Send the files of the finding: too large, and a quote could not be traced to a note.
- Let the thinker check quotes itself before the gate: the gate already does it, one check is enough. Reversed by 0176: the thinker runs the checks of the gate first, because only it can ask again.
