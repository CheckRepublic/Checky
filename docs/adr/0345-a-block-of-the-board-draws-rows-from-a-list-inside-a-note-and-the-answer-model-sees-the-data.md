# 0345 A block of the board draws rows from a list inside a note, and the answer model sees the data

Status: accepted
Date: 2026-11-29

## Context

Checky's board showed raw JSON for a question about the themes of the Teamwork page. The answer was two
tables over the single `team.harmony` note with the columns `themes`, `signals` and `quarters`, which are
lists of entries. Three causes:

- `Table` and `Chart` draw one row or mark per note. 24 of the 37 kinds a view can query hold lists or
  objects in their payload, among them every facts note (`work.facts`, `flow.facts`, `module.facts`).
- The answer model got one sentence per candidate note and the field names of each kind, without types.
  It could not know that `signals` is a list.
- The check accepted any field that exists, and the table printed an object as JSON cut at 120 characters.

## Decision

- `Table` and `Chart` take `rows`, the payload path of a list or an object. The block draws one row per
  entry, and its fields are fields of an entry. A new block `Cards` draws a few entries as tiles with a
  name, a large value and a sentence. All three take a `title`.
- The answer model gets `data` per candidate: the single values of the payload and, per list, the number
  of entries and the fields of an entry with the texts they take or one example number. At most 7,000
  characters per note and 60,000 in all, notes with lists first.
- The check refuses a column, axis or colour that holds a list of entries or an object, and names the
  fields of an entry in the error, so the one retry can correct it.
- A cell never prints JSON. A share reads as a percentage and minutes as a time, by the name of the field.
- A `Text` may hold a list (lines that start with "- ") and words between two stars.

The model still writes no number into a table, a chart or a tile. The dashboard reads them from the board.

## Consequences

- A question about a facts note gets a table, a chart or tiles of its entries.
- The prompt of the answer agent grows by the data of the candidates. Its version is 1.4.0, so kept
  answers are built again when their question is asked again.
- An answer written before this decision keeps its spec. Its nested cells now say "14 entries".

## Alternatives rejected

- Let the model write its own overview as Markdown with the numbers in it. The text check proves that a
  number occurs in a listed note, not that it stands beside the right name.
- One domain block per page, for example the theme tiles of the Teamwork page. It reads best for one
  kind and needs a block per kind.
