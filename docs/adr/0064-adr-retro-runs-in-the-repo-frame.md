# 0064. adr.retro runs in the repo frame

## Status

Accepted. Refined by 0227.

## Date

2026-11-28

## Context

adr.retro had the frame "pair" and expected the changepoints of its pair. Changepoints are found by comparing all steps of the history (record 0063), so drift.changepoint runs once per repo and its notes sit in the repo frame. A run in a pair frame sees them too, so every key pair would write the same drafts again.

## Decision

adr.retro has the frame "repo". It reads all current changepoints and takes those with the highest score, as before. Its logic, its keep-rule (record 0055) and the form of a draft (record 0120) are unchanged.

## Consequences

- The drafts sit in the repo frame. Every snapshot run and every pair run sees them, so detector.rules and classify.drift read the same decisions for every snapshot.
- One run per repo instead of one per key pair.

## Alternatives rejected

- Keep the pair frame and filter the changepoints by the window of the pair: a changepoint between two quarterly snapshots belongs to a light pair, and model thinkers do not run on light pairs.
