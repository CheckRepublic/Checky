# 0025. No embeddings: exact keys, FTS5 and one or two relation steps

## Status
Accepted

## Date
2026-11-28

## Context
Questions need a way to find notes. The model list of the CHECK24 proxy has no embedding model.

## Decision
- Exact lookup by kind, subject, frame and time.
- Full-text search over the `summary` with SQLite FTS5. Terms are joined with OR and ranked with bm25. Only current notes are returned.
- Then follow one or two relations from the hits.
- Embeddings are not built, whatever time is left. The plan says full-text search is enough for the demo.

## Consequences
- No vector store and no extra service.
- Search quality depends on clear one-sentence summaries. Every note must have one.
- Results are the same for the same board.

## Alternatives rejected
Embeddings: no embedding model is available at the proxy.
