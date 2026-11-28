# 0223. A changed rank is new input for the model thinkers

## Status

Accepted. Refines 0055 and 0177.

## Date

2026-11-28

## Context

A `finding.ranked` note holds its rank, in the payload and in the summary ("Rank 3 ..."). The id of a note
is a hash of its content, so a finding that enters the list above others gives every note below it a new id.
`triage.finding` and `judge.finding` key their earlier answers on the ranked note (0055, 0177), so they ask
the model again for findings whose measures did not change. An internal review measured it on the example
repository: one added rule violation at rank 1 changed 13 of 14 ranked notes, and 8 unchanged findings went
to the decision model again.

This happens only when a board is run again for the same commit with more findings than before: a detector
of a later build stage ran for the first time, a scanner file was added, or a threshold changed. A new commit
is a new frame, and every note of it is new anyway.

## Decision

The behaviour stays. The rank is part of what the model reads: the pack of a judgment holds the ranked note
with its rank and its four factors, and a judgment may refer to them. By 0177 the key covers what was sent,
so a changed rank is a changed input.

## Consequences

- The extra cost has a ceiling per snapshot: `triage_top_n` questions to the decision model (40) and
  `judge_top_n` judgments (10). In the three analyses of this repository that is about 0.001 USD and
  about 0.2 USD per snapshot with Sonnet, about 0.01 USD with Haiku.
- The order and the set of the findings do not depend on it (0014).

## Alternatives rejected

- Keying the answers on the candidate and the factors instead of the ranked note: a kept triage or judgment
  would then point to a ranked note that is no longer current, and the finding page joins the four notes
  through that id (0101).
- Taking the rank out of the ranked note: the rank is what the note is for, and briefing, findings list and
  answers read it from there.
