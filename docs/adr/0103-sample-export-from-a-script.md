# 0103. Sample export from a script

## Status
Accepted

## Date
2026-11-28

## Context
The views of stage 1 and 2 were built before the thinkers that produce their data. They need an export with two snapshots, a module graph with a cycle and its attachment, metrics, findings of many detectors, code excerpts, triage, judgments, briefings and all relations. Writing about 300 notes by hand, with ids and relations that match, does not stay consistent.

## Decision
`dashboard/scripts/build-sample.mjs` writes `dashboard/sample-results/sample/` in the layout of the exporter. It uses a fixed seed and sorted output, so the files are the same in every run. Ids are hashes of kind and key. The module edges are summed from the file edges of the attachment, the module metrics are computed from the graph, and the score of a finding is the product of its factors, so the sample cannot contradict itself. The written files are checked in.

The sample holds every state the views must show: a finding with a missing factor, a finding that was not analysed, findings without a judgment, a disputed judgment, a judgment that cites two excerpts, one judgment that names the candidate instead of the ranked note, a rule and a decision with `violates` relations, drift items of the type `new_usage`, and a briefing for each persona. File tables of `metric.value` have no attachment file, as in a real export.

## Consequences
- A change of a schema is one change in the script, then `node scripts/build-sample.mjs`.
- The sample is not real output. The list of fields the views read is part of the hand-over, and the views were also run on the real stage 1 exports of Artemis, Kafka and Hadoop.

## Alternatives rejected
- Hand-written JSON: the first sample had ten notes, this one has 315.
- Generate the sample with the Python fixture repo: the thinkers of stage 2 did not exist yet.
