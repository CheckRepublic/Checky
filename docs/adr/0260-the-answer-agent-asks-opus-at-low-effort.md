# 0260. The answer agent asks Opus at low effort

## Status

Accepted. Changes one line of the deploy config of 0226.

## Date

2026-11-28

## Context

On the deployed dashboard `answer.agent` asked `claude-opus-5-5` at effort `xhigh`, like the batch thinkers
(0226). That record already says that a deep effort for `answer.agent` fits a batch run and not the Ask page.
In the logs of the same day one answer at `xhigh` took 17.5 to 24.7 seconds.

A question is now asked in a conversation with Checky, and a person waits for the answer. So the time until
the answer counts as much as its depth. Measured on a copy of the Artemis board on 2026-11-28, one new
question per row, time from the start of `checky ask` to its output:

| Model | Effort | Seconds | Of these the model | Cost in USD | Result |
|---|---|---|---|---|---|
| Haiku 5.5 | low | 5.8 | 2.8 | 0.001 | three blocks, no sentence for Checky |
| Haiku 5.5 | medium | 15.3 | 12.1 | 0.002 | five blocks |
| Haiku 5.5 | high | 25.1 | 21.5 | 0.003 | no answer: stopped at the output limit |
| Sonnet 5.5 | low | 5.3 | 2.4 | 0.024 | three blocks; in a second question it lost the scope |
| Sonnet 5.5 | medium | 8.5 | 5.2 (two requests) | 0.048 | four blocks |
| Sonnet 5.5 | high | 10.1 | 7.1 | 0.029 | four blocks |
| Opus 5.5 | low | 6.8 | 3.8 | 0.048 | five blocks, with a sentence for Checky |
| Opus 5.5 | medium | 10.5 | 7.7 | 0.058 | three blocks |
| Opus 5.5 | high | 11.7 | 8.8 | 0.060 | three blocks |

Each row is one sample. Over both test questions and the saved questions Opus at `low` gave 7 valid answers
out of 7 at the first request.

## Decision

- In `deploy/models.yaml` the effort of `answer.agent` is `low`. The model stays `claude-opus-5-5`.
- The batch thinkers `judge.finding`, `adr.retro` and `topic.cluster` keep `xhigh`: nobody waits for them.
- `config/models.yaml` of the repository does not change (Haiku, no effort line).

## Consequences

- The effort is part of the model identity of a thinker (0226). The first run of `answer.agent` after the
  change answers every stored question of a repo again: the next `checky run` or `checky watch` round, or
  the first typed question. Measured on Artemis: 30 seconds for that first question, about 0.05 USD per
  stored question.
- Going back to `xhigh` selects the earlier answers again and asks nothing (0153).
- An answer at `low` is written with less thinking. The write gate checks it as before (0013, 0180).

## Alternatives rejected

- Sonnet at `low`: 1.5 seconds faster and half the cost, but it dropped the scope of one test question.
- Haiku at `low`: the cheapest, but its views had no sentence for Checky in both test questions.
- Keeping `xhigh` and showing a longer wait: 17 to 25 seconds of waiting in a live conversation.
