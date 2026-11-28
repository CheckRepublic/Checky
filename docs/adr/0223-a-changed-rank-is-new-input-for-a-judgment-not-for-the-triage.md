# 0223. A changed rank is new input for a judgment, not for the triage

## Status

Refined by 0246. Accepted. Refines 0055 and 0177.

## Date

2026-11-28

## Context

A `finding.ranked` note holds its rank, in the payload and in the summary ("Rank 3 ..."). The id of a note
is a hash of its content, so a finding that enters the list above others gives every note below it a new id.
`triage.finding` and `judge.finding` keyed their earlier answers on the ranked note (0055, 0177), so they
asked the model again for findings whose measures did not change. An internal review measured it on the example
repository: one added rule violation at rank 1 changed 13 of 14 ranked notes, and 8 unchanged findings went
to the decision model again.

This happens only when a board is run again for the same commit with more findings than before: a detector
of a later build stage ran for the first time, a scanner file was added, or a threshold changed. A new commit
is a new frame, and every note of it is new anyway.

## Decision

- `judge.finding` stays as it is. The rank is part of what the model reads: the pack of a judgment holds the
  ranked note with its rank and its four factors, and a judgment may refer to them. By 0177 the key covers
  what was sent, so a changed rank is a changed input.
- `triage.finding` no longer asks again. The decision model reads the candidate and nothing of the ranked
  note, so two requests for a finding at two ranks are the same request. The key of a triage answer is the
  candidate, and the triage note is derived from the candidate, not from the ranked note. The ranked notes
  still choose which findings are assessed.

## Consequences

- A finding that moves to another rank keeps its triage note. A review had measured two identical requests
  to the decision model for one unchanged candidate at rank 1 and at rank 2.
- For judgments the extra cost has a ceiling per snapshot: `judge_top_n` judgments (10), each with at most
  one more request when the first answer fails a check. In the three analyses of this repository that is
  about 0.2 USD per snapshot with Sonnet and about 0.01 USD with Haiku.
- The order and the set of the findings do not depend on it (0014).
- The version of `triage.finding` rises, so every board asks the decision model once more.

## Alternatives rejected

- Keying the judgments on the candidate and the factors instead of the ranked note: the model would have
  read a rank that the kept judgment no longer shows.
- Taking the rank out of the ranked note: the rank is what the note is for, and briefing, findings list and
  answers read it from there.
- A triage note derived from the ranked note and from the candidate: a kept note would point to a ranked
  note that is no longer current.
