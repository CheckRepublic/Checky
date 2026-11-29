# 0345. A model thinker past its time limit keeps what it has

## Status
Accepted. Refines 0294.

## Date
2026-11-29

## Context
A run past the time limit of its thinker ended as failed, and what it had emitted was dropped (0294). On the server `tone.comment` had 6,400 comments of Artemis to ask about, one request each, and 30 minutes. It did not get through, so every round asked from the first comment again, paid again, and timed out again. The page showed "stopped: timed out after 30 min" round after round.

A stop by a signal already works the other way for a model thinker: its output is complete at every model call and was paid for, so the run is partial and the next one asks only for the rest.

## Decision
- A model thinker that hits its time limit and has emitted or kept something ends as partial, with the same reason as before ("stopped: timed out after ..., the time limit of <thinker>"). The gate takes its output, and the next round asks only for what is missing.
- A deterministic thinker, and a model thinker without any output, still ends as failed and nothing is taken.
- A partial run drops no kept answer of a model (0316): only a failed run or a refused output does.

## Consequences
- A thinker that needs longer than its limit gets through over several rounds, and no answer is paid for twice.
- The runs page shows such a run as partial with the reason of the time limit, and "Work that is left" names the setting as before.
- The limit still frees the round after the same time. A thinker that asks very many items holds the thinkers behind it for one limit per round until it is done.
- A model thinker that hangs before its first output is failed as before.

## Alternatives rejected
- A longer limit for `tone.comment`, as `triage.change` and `adr.retro` have: it moves the edge and leaves the loop for the next repository that is larger.
- Keep the answers only in the store of kept answers and still fail the run: the notes would be missing on the pages until a run gets through in one piece, which may be never.
