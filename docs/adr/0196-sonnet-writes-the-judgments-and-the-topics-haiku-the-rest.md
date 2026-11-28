# 0196. Sonnet writes the judgments and the topics, Haiku the rest

## Status

Accepted. Sets the values of 0153. Extended by 0226.

## Date

2026-11-28

## Context

The model per thinker is a line in `config/models.yaml` (0153). Until now every line named Haiku 5.5. The
judgments of the first ten findings are the model text a reader sees first, on the start page.

Measured on Artemis at the head commit, the same ten findings and evidence packs, 58,492 input tokens:

| | Haiku 5.5 | Sonnet 5.5 |
|---|---|---|
| judgments accepted by the gate | 10 of 10 | 10 of 10 |
| cost | 0.008 USD | 0.158 USD |
| judgments with a fault a careful reader notices | 2 (a wrong count, a wrong reason) | 0 found |

The two Haiku faults: one judgment said "a single reference" where the pack states 2, and one called the
complexity of a file "concentrated" in a function with complexity 3. The gate cannot catch either: both use
only names and quotes of the pack. The other eight judgments were of the same use in both runs.

A topic sums up several findings in one or two sentences. In the first analysis of Artemis with Haiku one
topic said that client and server modules form one cycle in which nearly every module reaches every other.
Its members are two judgments about two separate cycles of 33 and 32 modules. The gate cannot catch this
either: every name and number is in the pack.

## Decision

- `judge.finding` and `topic.cluster` use `claude-sonnet-5-5`. The topic prompt also says that things the
  members keep apart stay apart.
- `adr.retro`, `answer.agent` and the default stay on `claude-haiku-5-5`. No comparison was made for them,
  and `answer.agent` also runs for every typed question, where the wait counts.

## Consequences

An analysis costs about 0.2 USD per repository instead of about 0.02 USD. A reader can still tell the model from the mark on each
judgment. One line in `config/models.yaml` or `CHECKY_CLAUDE_MODEL` changes it back, and only that thinker
asks again.

## Alternatives rejected

Sonnet for every model thinker: no measurement supports the cost.
Haiku everywhere: two faults in ten on the start page are too many for the text that is read first.
