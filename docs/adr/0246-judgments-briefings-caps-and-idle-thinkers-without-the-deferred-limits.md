# 0246. Judgments, briefings, caps and idle thinkers without the deferred limits

## Status

Accepted. Refines 0045, 0193, 0223 and 0224. Refined by 0322 (the judge prompt names the size measures of a hotspot).

## Date

2026-11-28

## Context

The build plan kept six known limits of the thinkers and the dashboard open:

- `judge.finding` asked the model again when only the rank of a finding changed (0223), because the ranked note
  was in its pack.
- Every judgment on the three boards said "confirmed". The prompt called a finding confirmed "when the pack
  shows the problem", which it always does. Opus wrote doubts into its claim and still said "confirmed". One
  "against the goal" verdict of Artemis read a goal to declutter `core` as a goal about who may use `core`.
- The duplicate detector read a division right after "}" as a regex in TypeScript (0193).
- A snapshot without any finding got no briefing (0045).
- The manifest stated one cap for all detectors, the smallest (0224), and two dashboard pages used a fixed cap
  of 40.
- On Hadoop three thinkers never ran, and the dashboard did not say why.

## Decision

- **Judgments without the rank.** The pack of `judge.finding` holds the candidate, its code, the graph, the triage
  and the drift verdicts, not the ranked note. The ranked notes only choose the findings. The judgment is
  derived from the candidate and keyed on what was sent, so a finding at a new rank keeps its judgment. None of
  the 30 judgments on the boards used the rank. Version 1.3.0.
- **Verdicts that weigh doubts.** "confirmed" needs a pack that shows the problem and nothing that weakens it;
  "disputed" names the ways a measurement misleads (few commits behind a high churn percentile, complexity in
  many small functions, an import only a comment uses); a claim that names a weakening reason is not
  "confirmed". `classify.drift` reads a goal about the size or content of a module as no goal about its users.
  Version 2.5.0.
- **Regex or division after "}".** After "}" a slash starts a regex only when the brace closed a block of
  statements. A brace opens a block after ")", ";", "}", "=>", "else", "do", "try", "finally" or a name; after
  "=", "(", "," and the like it opens an object (after the braceIsBlock rule of acorn). Version 1.2.2. On the
  four Artemis snapshots this changes no token.
- **A calm briefing for no findings.** `briefing.persona` needs the personas and the metrics; the ranking is
  optional. A snapshot whose structure detector finished and that has no candidate gets a briefing with the
  mood calm and the payload `detectors` (which detector thinkers checked it: the scanner import only checks the
  newest snapshot, and a "not analysed" marker means not checked); `mood_reason` names those that did not. A snapshot whose detectors did not run, or whose ranking did not run yet, still gets none.
  Version 1.3.0.
- **A cap per snapshot and detector.** The manifest states `limits.by_frame`: per snapshot frame and detector the
  cap of the runs that wrote its current findings, null when one of them has none. The smallest cap stays for
  older readers. `rank.score` reads "new since" against the cap the detector ran with at the earlier snapshot.
  The dashboard reads the cap per detector and snapshot for "gone" findings, rule totals and the before/after
  page; the fixed 40 is gone. detector.rules writes at most the cap per rule, so its findings are counted against
  the cap per rule.
- **Idle thinkers.** The manifest lists in `idle` the thinkers of the catalogue that never ran on the board, each
  with the needed kinds no note has and the thinkers that write them. The Runs page shows them with a sentence
  each: no changepoint, no rule stated, no decision record.

## Consequences

- The new versions of `judge.finding` and `classify.drift` make every board ask the models once more (about
  1.15 USD for the three boards, approved), and saved answers that show replaced judgments or verdicts are
  answered again when asked.
- `briefing.persona`, `detector.duplicates` and `rank.score` run again for free; their notes stay the same where
  their input did.
