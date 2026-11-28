# 0148. The TypeScript view query returns what run_query returns

## Status

Accepted. Refines 0105 and 0106.

## Date

2026-11-28

## Context

`docs/views.md` is the contract for the query of a view block. `run_query` in `views.py` and `viewQuery.ts` in the dashboard both implement it. On the real exports 11 of 39 test queries gave different notes in TypeScript: a query without `limit` was cut to 200 notes (Python returns all), a light snapshot label such as `2025-04` was not known as a frame, a `where` on a payload field that holds a list never matched, and `payload.<name>` was not understood. The cut at 200 was the worst: notes are sorted by date, so a chart over all snapshots drew only the oldest ones.

## Decision

- `viewQuery.ts` follows `run_query` step by step: frame (key or label, light frames included), `where` (a list matches when one element is equal, a missing field is null, `payload.` reaches a payload field with the name of a base field, a path does not use a key that contains a dot), `from` and `to` as text on the length of the bound, sort by `valid_from` and id, then `limit`. Without `limit` all matches are returned.
- The base fields are the eight of `BASE_FIELDS` in `views.py`. `subject` and `subject.ref` are lists. A Table joins a list with commas, a Chart and a Timeline take the first element.
- A query that the Python check would refuse (a `where` value that is a list, a bad date, a limit below 1) gives a visible box, not a guess.
- A component may draw fewer notes than the query returns and says so: a Table shows 15 rows and opens up to 200 on request, a Graph draws 48 notes, a Timeline 600 dots, a bar chart its 30 largest bars.
- A Table over more than one frame gets a column "Snapshot", so the same module at 13 snapshots is not 13 equal rows.
- Bars over names are sorted by value. Bars over a date keep the order of time.
- A list of note ids in a Table cell (members, basis) is a list of links.

## Consequences

- Run on the three real exports against the boards they were written from: 39 queries, 13 per repository, same ids in the same order in Python and TypeScript.
- Every answer and briefing view spec of the three exports (38 specs, plus the answers to five test questions) and four specs that put every generic component on real notes render without a "Block not drawn" box.
- Not compared: notes of a light frame that the export holds without payload. The dashboard never returns them.

## Alternatives rejected

- A default limit in both implementations: a chart over time needs all snapshots, and the model that writes a spec does not know the number of notes.
