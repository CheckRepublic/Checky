# 0082. A text in a view names only numbers that its listed notes contain

## Status
Accepted. Refined by 0180, 0184 and 0211.

## Date
2026-11-28

## Context
The answer agent selects, it does not calculate. `Text` and the `text` of a `MascotCallout` are the only places where a model writes free text into a view. A model can round, add up or invent a number there.

## Decision
- A number is a run of digits with an optional decimal part that is not inside a word, an id or a hash.
- Every number with two or more digits in the text must occur, with the same value, in the flattened text of the notes the block lists (`note_text` of the write gate: id, summary, payload, subject, locator).
- Single digits are not checked. "2 modules" passes.
- The text also passes the rule of the write gate (`check_references`, 0180): pull request numbers, commit hashes and back-ticked names must be in the listed notes, by type. Titles and tab titles follow the same rule (0184).
- A text without listed notes may name no such number and no such name. Code paths, lines and
  symbols also need evidence from the listed notes (0211).

## Consequences
- "0.8" for a stored 0.75 and "75 percent" are refused. The model has to point at the note instead.
- A year or a date in a text is refused unless a listed note contains it.
- The check is on the value, so `12` matches a stored `12.0`.

## Alternatives rejected
- A substring test: "12" would pass because some note id contains "12".
- Checking single digits too: almost every sentence with "one" written as "1" would fail.
- No free text at all: the view could not say "nothing matches the question".
