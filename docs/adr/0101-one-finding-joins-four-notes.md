# 0101. One finding joins four notes

## Status
Accepted

## Date
2026-11-28

## Context
What a reader calls a finding is spread over up to four notes: `finding.candidate` (the measurement), `finding.ranked` (rank and score), `finding.triage` (decision model) and `judgment` (LLM). `payload.finding` of a triage or a judgment may hold the id of the ranked note or of the candidate. Links to a finding come from briefings, lists and view specs, and they may carry either id.

## Decision
`lib/findings.ts` builds one index per export: every ranked note with its candidate, plus candidates without a ranked note. Triage and judgment are attached by `payload.finding`, whichever of the two ids it holds. The page `/[repo]/findings/[id]` and `FindingList` accept the id of the ranked note or of the candidate.

A candidate with `analysis_status` "not_analysed" never appears in the ranked list, also when a ranked note exists for it. It is listed apart as "not analysed" with the sentence that this is no statement about the code.

A finding without a judgment is a normal state and is said in words. A judgment note with the status "rejected" is named as rejected. Judgments that the write gate refused exist only as a count and a reason in the runs of the manifest. The finding page states that count when the finding has no judgment, because the export does not say which finding a refused judgment was about.

The finding page reads top to bottom: statement, measurement, graph, code, interpretation, related, trace. Code excerpts are the `code.span` notes the candidate points to with an `evidence` relation. Related notes are rules, decisions, drift notes, topics and changes one relation away from one of the four notes, with `violates` first.

## Consequences
- A model never changes which findings are listed or their order. Its text stands next to the measurement.
- The index is rebuilt only when a notes file changes.
- When two judgments point at one finding, the one with the smaller id wins. The export should hold one.

## Alternatives rejected
- Find the judgment through relations only: the thinker would have to write the relation in a fixed direction, and the payload field already says it.
- Show not analysed findings at the end of the ranked list: they would read as "least important problem".
