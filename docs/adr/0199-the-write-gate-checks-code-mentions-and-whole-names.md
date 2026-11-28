# 0199. The write gate checks code mentions, whole names and every spelling of a reference

## Status

Accepted. Refines 0180 and 0181.

## Date

2026-11-28

## Context

The typed check of 0180 still let unsupported claims pass:

- "PRs #13013 and #42" named 42 as a pull request, because the label covered only the first number.
  "pr #42" and "PULL REQUEST #42" passed, because the label was matched by case.
- A back-ticked name passed when it was a part of a longer name of the pack: `Schedule` for `Scheduler`,
  `HistoryRepo` for `OrderHistoryRepository`.
- "commit 1234567" passed, because a hash was only recognised with a letter in it.
- A file with a line in plain prose ("src/billing/InvoiceAdapter.java:100") was checked only by the thinkers
  that asked for it (0181), not by the gate. A file name with several dots ("ghost.component.ts:991") was not
  recognised at all.

## Decision

- A pull request label covers every number of its list, in any spelling and case.
- A name stands in the pack only as a whole name: the sign before and after it is no letter, digit or
  underscore. This holds for back-ticked names, file paths and code names.
- A hash of digits only is a commit when the word "commit" stands before it.
- The gate runs the check of code mentions on every model text: a file with a line needs a place of the pack
  that covers the line, and a file path must stand in the pack. For the kinds `adr` and `topic`, whose packs
  hold no code of their own, a code name without back-ticks must stand in the pack too.
- File names may have several dots. A file name without a folder counts as a file when it has a code ending
  such as `.java` or `.ts`. Endings that are also product names (`.js`, `.md`) are left out.

## Consequences

A model thinker that wants a second request runs the same functions before it emits. A judgment may still
name a common word with a capital inside it ("JavaScript") without back-ticks: the name check without
back-ticks is not applied to judgments, because their packs are code and such a word would cost the judgment.

## Alternatives rejected

The name check without back-ticks for every kind: it refuses judgments for common words.
Keeping these checks in the thinkers only: a thinker that forgets them writes unsupported text.
