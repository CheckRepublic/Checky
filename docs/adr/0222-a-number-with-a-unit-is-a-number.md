# 0222. A number with a unit is a number

## Status

Accepted. Refines 0082 and 0184.

## Date

2026-11-28

## Context

A text of a view may state only numbers that a listed note contains (0082), and headings follow the same
rule (0184). The rule read a number only when no letter followed it, so that the digits of a hash or of a
name are not taken for a number. That also let every number with a unit pass: "42ms", "37x", "120k", "90s".
None of them had to be in a note. An internal review found it, and a second reviewer confirmed it on the
final code.

## Decision

- A number may carry up to three letters behind it. The digits count as the number, the letters are its unit.
- The same reading applies to the notes, so "42ms" in a note vouches for 42 in a text.
- Digits behind a letter, an underscore or a dot are still no number ("v12", "n_12ab"), and digits followed by
  letters and more digits are not either ("1eee080c", a time stamp such as "28T10").

## Consequences

- An ordinal such as "10th" counts as the number 10 and needs a note that holds 10.
- A short hash made of digits and at most three letters at its end reads as a number. A commit is cited with
  the word "commit", and the write gate checks that form.

## Alternatives rejected

- A list of known units: it misses the next unit a model writes.
- Any run of letters behind the digits: it reads hashes as numbers.
