# 0120. A derived decision is a draft with checked sources

## Status
Accepted. Refined by 0231, 0233 and 0234.

## Date
2026-11-28

## Context
`adr.retro` writes decisions nobody wrote down, from a changepoint and the changes of its window. Such a text is a guess. It must be recognisable as one, and it must not invent sources.

## Decision
- The note has kind `adr`, level 3, `origin` "derived", `adr_status` "proposed" and note status "proposed".
- `adr_id` is "derived-" plus the first 8 characters of a hash of the changepoint id. The same changepoint gives the same id.
- `date` and `valid_from` are the end of the window. The subject is the decision id plus the modules of the changepoint.
- The pack: the changepoint, its drift items (largest first, at most 20) and up to 8 changes merged in the window that touch its modules. Changes with a pull request number and an intent text come first. The window is compared by whole days.
- The model returns `sources`, note ids of the pack. The thinker refuses a draft without sources or with a source outside the pack, and writes an `evidence` relation to each source.
- The gate checks pull request numbers, commits and back-ticked names in context, decision and consequences. The kind `adr` now lists `title` as a checked text field too.
- A derived decision never causes a rule violation. `classify.drift` marks drift against it with `against_derived_adr` (0059).

## Consequences
- The origin "confirmed" is reserved for a draft a human accepted. This thinker never writes it.
- A draft is visible in time-related queries from the end of its window on, not only from the snapshot it was derived at.

## Alternatives rejected
- A kind of its own for drafts: the views would need two timelines for one concept.
- Drop unknown sources and keep the draft: a draft that cites what it did not see is not trustworthy as a whole.
