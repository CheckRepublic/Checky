# 0183. A view is bound to the scope and the cutoff of its question

## Status

Accepted. Refines 0080 and 0084.

## Date

2026-11-28

## Context

A question about orders as of June 2025 got a table with orders and billing from February 2025 and October
2026: the prompt asked for a "to" bound, nothing enforced it. A reused answer copied the spec of another
question. A query with an equality filter on "id" selected a note that was no candidate, got no relation,
and the answer stayed fresh when that note was replaced. A ModuleMap of a quarterly snapshot passed the
check, but the dashboard draws graphs only for key snapshots.

## Decision

- `views.bind_view` writes the scope into every query as `where.subject` and the cutoff as `to` (the earlier
  bound wins. A bare date includes its whole UTC day, 0213). A query that names another subject
  is an error.
- `views.bounds_errors` refuses a named note outside the scope or after the cutoff. With a cutoff, ModuleMap,
  GraphFocus and DiffGraph need a snapshot or pair that ends at the cutoff or before. With a module scope,
  GraphFocus shows that module, ModuleMap highlights only it, and DiffGraph is refused.
- With a scope or cutoff, AdrTimeline must name matching decisions. The dashboard checks both
  bounds and omits violations in these views (0212).
- A kept historical graph must still point to the same frame (0214).
- answer.agent binds and checks every final view, also a reused one. A reused view that fails is not used, and
  a new view is built.
- A literal filter `where.id` names that note: it must be a current note and a candidate, and it gets a
  `relates_to` relation, so the answer goes stale with it (`named_notes`).
- ModuleMap and GraphFocus take only key snapshots, DiffGraph only key pairs. The prompt lists them as
  `graph_snapshots` and `graph_pairs`.

## Consequences

The rows a scoped question shows are the rows of its scope and time. Questions with a module scope cannot
show the whole module map.

## Alternatives rejected

Filtering in the dashboard: the spec on the board would still say something else than the view.
