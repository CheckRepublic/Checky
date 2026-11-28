# 0100. Urgency colours separate from authorship colours

## Status
Accepted

## Date
2026-11-28

## Context
Colour says who wrote a note: blue for a deterministic thinker, amber for an LLM, grey dashed for the decision model (record 0091). The views of stage 2 also need to say how urgent a place is: the lights per module in the briefing (green, amber, red) and the finding badge of a module on the map. Amber for "medium" would read as "written by an LLM".

## Decision
A second scale stands for urgency: `--out` (red), `--warn` (orange, new token with `--warn-bg`), `--core` (green), and grey for "not analysed". It is drawn as filled badges and round lamps, never as a left edge or a chip, which are the shapes of the authorship colours. The light "amber" of a briefing is drawn in `--warn`.

The badge of a module follows its worst finding by rank: red when the module has a finding among the first ten (the "fix first" range), orange for findings of lower rank, grey when it only has findings that were not analysed.

Model text always sits in a `ModelBlock`: amber edge and the label "LLM" for a judgment, dashed grey edge and the label "decision model" for the triage. Measurements are mono digits with blue bars. A score factor without a measurement is hatched and labelled.

## Consequences
- A reader can tell a warning from model text by colour and by shape.
- `globals.css` has two more tokens. Nothing else of the shell changed its look.
- The badge rule can disagree with the light of a briefing, because the briefing thinker sets its lights with its own rule.

## Alternatives rejected
- Amber for both meanings: the central colour rule of the product would no longer hold.
- Badge colour from the severity factor of the detector: a rule violation of rank 200 would be red.
