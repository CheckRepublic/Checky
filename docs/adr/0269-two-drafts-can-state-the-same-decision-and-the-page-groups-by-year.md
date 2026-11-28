# 0269. Two drafts can state the same decision, the page groups by year, and a rejection can say "not architecture"

## Status
Accepted. Refines 0121, 0234 and 0235. Refined by 0273 (no year folds, the coverage moves to the info of the history).

## Date
2026-11-28

## Context
With occasions over the whole history a repository has dozens of drafts, later hundreds. `relate.adr` asked 30 pairs. The same choice can come from a step and from a batch, with other first changes and so with two ids. The page showed one time line. And nothing recorded how often the sorting of changes was wrong.

## Decision
- `relate.adr` asks up to `relate_max_pairs` pairs, by default 1,000, and may use 1,000,000 tokens. Pairs that share more come first as before. Of two pairs that share as much, the one dated within 120 days comes first. So the limit keeps the pairs within the same module and period.
- The choice `same_decision` is offered whenever one of the two is a draft, not only for a draft next to a written record. It is still written as `relates_to` with the selector "same decision".
- The page folds a draft with such a relation into the other decision: into the older one, or into a newer record that is no draft. A chain is followed to the decision that is shown. The folded draft is listed under "restates another decision", keeps its anchor, and counts nowhere else. Nothing is deleted on the board.
- The page groups decisions by year, the oldest year first, as the list is sorted by default. A year is a fold that is open. In a year the documented, confirmed and reasoned decisions come first, and the guesses are a fold. The search and the zoom of the time strip hide a year without a match. The sort order holds within a year: the years keep their order.
- A panel "What was checked" reads `adr.coverage`: changes checked, architecture decisions and the changes behind them, feature decisions, changes without a decision, changes still waiting, steps read, and per year how much is read.
- A decision shows its kind, the sentence why, and "unsure" where no change of the module graph was measured.
- A rejection can carry a ground: `checky review ... --verdict rejected --ground not_architecture`, the button "Not architecture" in the form. The review log keeps it, and `adr.coverage` counts these rejections.

## Consequences
- Measured on Artemis with 290 drafts: 1,000 pairs, 0.04 USD, about 3 minutes. 396 relations, 5 of them "same decision", all five about a choice that came from two occasions (the move to standalone Angular components, the module APIs, DTOs at REST endpoints). The page shows 285 decisions.
- A limit of 200 pairs found 4 of the 5, so the default is 1,000.
- A pair answered "unrelated" is still asked again when the thinker runs (0121). With 1,000 pairs that is about 0.02 USD per run.
- A duplicate is found only when its pair is among the pairs asked. With far more drafts the limit may cut such a pair.
- Every card is rendered on the server. The page of Artemis with 290 decisions is 8.4 MB of HTML. It loads, and it needs paging or folded years next.

## Alternatives rejected
- Merge duplicates in `adr.retro` by title words: no model, and two titles for one choice share few words.
- Drop the newer draft from the board: a wrong answer of the decision model would delete a paid draft.
- Group by module: a decision names several modules and would stand in several groups.
- A verdict of its own for "not architecture": every reader of verdicts would need the new value. A ground is one optional field.
