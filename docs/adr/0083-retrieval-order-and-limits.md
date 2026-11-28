# 0083. Retrieval: exact subject keys, full text, graph steps, in a fixed order

## Status
Accepted. Refined by 0213.

## Date
2026-11-28

## Context
`answer.agent` needs candidate notes for a question. The concept rules out embeddings. The result must be the same for the same board and the same question, and it must work through the read-only lookups a thinker has.

## Decision
- Exact: every word of the question is looked up in the subject index as module name, file path, persona id, decision id and rule id, as written and in lower case. The subject of the scope counts as named. There is no list of all subjects to scan.
- Full text: SQLite FTS5 over the summaries, after a short list of English stop words is removed from the question. With a scope, only notes with the scope subject count.
- Graph: only when exact and full text give fewer notes than the limit. Two steps: down along `derived_from` and `evidence`, up along incoming `derived_from`. A note with more than 50 relations in one direction is not left in that direction. One step looks at up to 5 times the limit.
- Order: exact, full text, graph notes of level E2 to E4, other graph notes. Inside a group: relevance at `as_of`, then the newer `valid_from`, then the id.
- Without `as_of` the newest note found sets the time. A date cutoff includes its whole UTC day
  (0213). No clock is read.
- Left out: notes with relevance 0 at `as_of` (superseded, rejected, not yet valid), notes that are not current, and the kinds `question`, `answer` and `persona`.

## Consequences
- A question that names a module gets the notes of that module first, the latest snapshot before older ones.
- With a full first group the evidence one relation away does not make it into the result. The dashboard follows relations itself.
- A question in another language than the summaries finds only exact keys.
- Decision ids and rule ids are looked up in addition to the three subject types of the task text.

## Alternatives rejected
- Embeddings: no model for them is available, and exact keys hit better for questions that name a module.
- Relevance then id only: all state notes have the same relevance, so old and new snapshots would mix by hash.
- Full text with stop words: "is" and "the" matched most summaries and filled the result.
