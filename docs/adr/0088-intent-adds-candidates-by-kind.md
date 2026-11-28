# 0088. The intent of a question adds the newest notes of its kinds to the candidates

## Status
Accepted

## Date
2026-11-28

## Context
"What should we fix first?" is the main question of the product. It names no module and shares no word with the summary of a ranked finding. Retrieval by keys and full text finds little for it.

## Decision
- This is an addition to the task text, which names `retrieve.find` only.
- Each intent has kinds: `briefing` has `briefing` and `finding.ranked`, `findings` has `finding.ranked`, `drift` has `drift.item` and `drift.changepoint`, `decisions` has `adr` and `rule`, `history` has `drift.changepoint`. `module` and `other` have none.
- Up to 10 notes of these kinds join the candidates: in scope, valid at `as_of`, newest snapshot first, inside it by rank, then id.
- Retrieval fills the rest up to 40 candidates and comes first in the list.

## Consequences
- A general question about problems always has the top of the ranking among its candidates.
- The order of the findings comes from the fixed rank. The model only picks from it.
- The intent comes from Jev and can differ between two calls. Then the candidates differ too.

## Alternatives rejected
- Leaving it to full text: the fake answer and the real one would often show no finding at all.
- Always adding the top findings: a question about one decision would carry ten unrelated candidates.
