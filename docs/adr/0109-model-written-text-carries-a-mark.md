# 0109. Model-written text carries a mark

## Status
Accepted. Refined by 0234, and on 2026-11-29 (see Refined): Checky says it.

## Date
2026-11-28

## Context
The views of stage 3 to 5 mix measurements with text that a model wrote: derived decisions, verdicts on drift, topics, the title and the text blocks of an answer. A reader must see which is which without opening the note.

## Decision
One component, `ModelText`, wraps every piece of model-written prose: an amber edge and a chip with the thinker type and the model name for an LLM, a dashed grey edge for a decision model. `ModelTag` is the chip alone.

- A derived decision is a card with a dashed amber frame, the chip "derived, not confirmed" and its sources linked. On the time line it is a hollow dashed mark; a documented decision is a solid one.
- A verdict of `classify.drift` is a dashed chip with its confidence and the notes it rests on. A verdict against a derived decision is called a signal, not a violation.
- A topic card has an amber top edge, and its description sits in `ModelText`.
- In an answer, the title, every Text block and a sentence given to MascotCallout carry the mark. The line under the title says that the model chose the blocks and that numbers, graphs and code come from the board.
- Tables, time lines and the note graph mark each note with the colour of its thinker type.

## Consequences
- Blue, amber and dashed grey mean the same on every page.
- Text from a documented decision is not marked, because a file in the repository states it.
- The mark relies on the thinker type in the manifest and on `payload.origin`. A note without either is drawn neutral.

## Alternatives rejected
- Mark whole pages as model-written: most of each page is measured.
- An icon instead of an edge and a chip: easier to overlook in a dense table.

## Refined

2026-11-29. The product owner on the yellow "LLM" chip: "we want to make Checky the main character, can
we remove it and let Checky say it instead?"

- `ModelTag` is Checky's still face (18 px) and the word "Checky" in the amber chip. Its tooltip, and a
  copy for screen readers, says "Checky wrote this from measured facts", with the model name when it is
  known. A decision model is the dashed teal chip with "Checky's verdict, from the decision model".
- The amber edge and frame stay. The rule is the same: what Checky says on a page a model wrote from
  measured facts; everything else on the page is measured.
- User-facing text does not say "LLM" or "language model". The thinker type is called "model" in the
  pipeline graph, the thinker chips and the runs page.
- The key in the header names the marks "Measured", "Checky" and "Checky's verdict", and says that a
  model writes Checky's text.
- The model name moves from the chip into its tooltip, also beside the date in the decisions list (0234).
- The briefing hero says "Checky wrote this from measured facts" with his face. A news tile a model
  wrote carries Checky's mark; a tile the program built says "measured". The finding page heads the
  review "Checky's review", or "No review".
- The marks in the chat say "written with a model", "blocks chosen with a model, facts from the board"
  and "quick answer from this page, written with a model". They still name the model, because in the
  chat Checky also says lines that use no model ("from the board, no model").
