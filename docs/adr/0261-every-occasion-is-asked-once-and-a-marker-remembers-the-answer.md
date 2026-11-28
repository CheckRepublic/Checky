# 0261. Every occasion is asked once, and a marker remembers the answer

## Status
Accepted. Refines 0056, 0231 and 0233. Refined by 0263: the occasions are steps and batches, and a marker is found by its kind and by who asked.

## Date
2026-11-28

## Context
`adr.retro` asked about the four changepoints with the highest score and about six single changes. On Artemis that reached 9 occasions of several hundred, and 15 drafts was the most a run could write. An answer without a decision left no note, so the same change was paid again whenever the thinker ran with other inputs (0233). The record of decisions should be built once over the whole history and then follow the repository.

## Decision
- One mechanism for the first run and for every later one: an occasion is asked once, and the answer is remembered.
- The memory is a note of the new kind `adr.occasion`, written after the drafts of the answer. It holds the sort of occasion, its anchor, the change ids the model read, the number of decisions, their ids, the number of refused entries, the model and the `input_key`. It is derived from the anchor, so `earlier()` finds it.
- An occasion with a marker for the same pack, thinker version and models is not asked. Its marker and its drafts are kept. This holds for an empty answer too, and for an answer whose entries were refused after one more request.
- The limits `adr_max_changepoints` and `adr_max_candidates` are gone. Every changepoint and every candidate is an occasion.
- A run may use `adr_budget_tokens` tokens, by default 400,000. The environment variable `CHECKY_ADR_BUDGET_TOKENS` wins, for the first run over a long history. `Thinker.token_budget(ctx)` is the hook: the default is the class value `budget_tokens`.
- When the budget is used up the run is partial (0151). The next run keeps what is answered and asks the next occasions.

## Consequences
- The first run of a repository is partial until every occasion has a marker. `checky run` again, or `checky watch`, goes on.
- The budget is no part of the fingerprint. Another budget is no other input, it only moves where a run stops.
- A marker stands for a paid answer. A new version of the thinker or another model asks every occasion again, as for every model thinker.
- A call the model service refused as a whole (`ModelRefused`) leaves no marker and is asked again by the next run.
- One note more per occasion on the board and in the export.

## Alternatives rejected
- Keep the counts and raise them: the same occasions would still be picked by rank, and an occasion below the line is never asked.
- A table of asked occasions in the board meta: state outside the notes, which no view and no export rule sees.
- Write a draft with an empty text for "no decision": every reader of `adr` would have to filter it out.
