# 0160. Ask uses the completed analysis

## Status

Accepted. Refines 0089 and 0130.

## Date

2026-11-28

## Context

Concurrent questions can each copy the same earlier set of questions, then race to publish it. A missing
board can also replace a finished export, and moved refs can change which findings the answer sees.

## Decision

- The CLI locks a file next to the board before writing. The lock covers the question, answer and export.
  The analysis and export commands use the same lock. A waiting command writes its message to stderr.
- Ask requires recorded frames and a completed analysis of the requested repository. The analysis command
  records the repository name in board metadata. Older boards identify it through a current snapshot or
  module map. Ask checks the board read-only and exits with code 3 if there is no completed analysis.
- The answer runner uses the recorded frames and leaves the board's frame and thinker metadata intact.
- The CLI checks that the date and time exist. An invalid time already on a board gives notes zero
  relevance for that date.

## Consequences

Earlier questions stay current when several people ask at once. An ask published after a ref moves still
describes the snapshots of the completed analysis.

## Alternatives rejected

Re-resolving refs on ask would let a question change the scope of the analysis.
