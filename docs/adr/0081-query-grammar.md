# 0081. The board query: equality only, exported kinds only, fixed order

## Status
Accepted. Refined by 0213.

## Date
2026-11-28

## Context
Generic components (Table, Chart, Graph, Timeline) take a board query. Python runs it for checks and for the command line. The dashboard runs the same query in TypeScript on the exported JSON. Both must return the same notes.

## Decision
- A query is `{kind, where?, from?, to?, frame?, limit?}`. It returns current notes of one kind.
- `where` knows equality only. A field that holds a list matches when the list contains the value. `true` is not `1`. A missing field is `null`.
- A field is a base field (`summary`, `valid_from`, `status`, `level`, `confidence`, `id`, `subject`, `subject.ref`) or a payload path with dots. `payload.<name>` reaches a payload field that has the name of a base field. Base fields win.
- A payload field is valid when the schema of the kind names it, or when at least one current note of the kind has the path.
- `from` and `to` bound `valid_from`, both inclusive, compared as text on the length of the bound. So a day as `to` includes the whole day.
- `frame` is a frame key or a label. Labels are translated through the frames of the run, in the dashboard through `manifest.json`.
- The result is sorted by `valid_from`, then `id`. `limit` cuts after sorting.
- A kind with `export=False` cannot be queried. The dashboard would see only the notes that happen to be linked.
- Core change: every exported note carries `"current": true|false`. The export also holds replaced notes that an exported note still points to. Without the flag the dashboard cannot tell them apart.

## Consequences
- The TypeScript version is a few lines and needs no date library.
- There is no "greater than", no "or" and no free sort order. A component sorts its rows itself.
- A view cannot list commits, pull requests or CI runs through a query.

## Alternatives rejected
- Operators in `where` (`{"gt": 5}`): more to check and to port, and no view needs it yet.
- Parsing every returned note's time: query bounds and note times use a fixed UTC format.
  The comparison of an existing upper bound and a question cutoff uses instants (0213).
- Allowing every registered kind: the same spec would show different rows in Python and in the dashboard.
