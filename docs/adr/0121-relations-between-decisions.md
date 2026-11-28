# 0121. relate.adr writes relations only, for pairs that share a module or a title word

## Status
Accepted. Superseded in part by 0130 and 0136. Refined by 0235 and 0269.

## Date
2026-11-28

## Context
Decisions replace or refine each other. Asking a model about every pair grows with the square of the number of decisions.

## Decision
- Two decisions form a pair when they share a module in the subject, or a word of the title with four letters or more that is not a filler word.
- Decisions are ordered by `payload.date` (or `valid_from`), then decision id. Pairs are built older first. The first 30 pairs are used.
- One choice question per pair: `supersedes`, `patches`, `relates_to`, `unrelated`. The relation goes from the newer to the older note, with the confidence of the model. "unrelated" writes nothing.
- The thinker writes no notes, so `produces` is empty.
- A pair for which a run stated one of the three relations is not asked again. The thinker looks the relation up with its history (`current_only=False`) and states it again, with the same type and confidence. A relation is current only while a current run states it (0130), and the two notes belong to other thinkers, so nothing else would carry it over.
- The relations with an earlier answer are stated first, the open pairs are asked after them. So they stay when the token budget ends during the run.

## Consequences
- A pair answered "unrelated" leaves no trace and is asked again when the set of decisions changes.
- A relation carries no record of the model that proposed it. After a switch of the mode or the model the earlier answers are stated again and not asked again. A board that has relations of the fake gateway must be rebuilt before a live run.
- A draft decision can supersede a documented one in a relation. The relation is a proposal with a confidence. A reader of the relation must look at the origin of its source.

## Alternatives rejected
- A note per pair to remember "unrelated": a new kind for a small saving.
- All pairs without a filter: too many calls for unrelated decisions.
