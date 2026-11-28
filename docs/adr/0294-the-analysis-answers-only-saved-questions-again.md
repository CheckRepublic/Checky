# 0294. The analysis answers only saved questions again

## Status

Accepted. Refines 0290 and 0260.

## Date

2026-11-28

## Context

`answer.agent` runs in every round of `checky watch`. When a new commit replaces notes that an answer
shows, the answer is stale, and the watcher answered every stale question again with a paid model call:
the saved questions of `config/repos/<repo>.yaml` and every question a visitor typed on the Ask page.
Typed questions are never removed. On the live board on 2026-11-28 there were 10 questions, 3 saved and
7 typed. The watcher ran `answer.agent` 14 times that day and spent 3.2 USD on it, of the 9.08 USD it
spent in all, against a day cap of 10 USD.

A typed question belongs to one login (0228), and a login lasts 24 hours. The Ask page already says when
an answer is stale: "N of the notes this answer shows were replaced since it was written." The maintainer
chose to refresh a typed answer on demand.

## Decision

- A run of the analysis answers a question again only when the question is saved (`payload.saved`): the
  questions of the repo config and the ones an admin saved. A saved question without a fresh answer is
  answered as before.
- A typed question keeps its current answer, also a stale one. Its login gets a new answer by asking
  again; `checky ask` then writes a new question note and answers it.
- A typed question that has no answer at all, for example because its command was stopped, is answered
  once by the next run of the analysis.
- `checky ask` is unchanged: it answers only its own question (0290).
- The version of `answer.agent` stays the same, so no kept answer is paid again because of this change.

## Consequences

- After a new head the watcher pays only for the saved questions whose answers went stale: 3 on Artemis
  on 2026-11-28.
- A typed answer can be stale. The Ask page says so, and the login asks again for a new one.
- A typed question whose answer is an error answer (0182) is not asked again by the analysis, also when
  one of its candidates is replaced.
- After a change of the models (0260), an answer typed before the change keeps the answer of the old
  models until its login asks again. Saved questions are answered by the new models in the next run.

## Alternatives rejected

- Answer again the typed questions of the last 24 hours, the time a login lasts: it costs more, and the
  maintainer chose refresh on demand.
- Remove typed questions when their login ends: it deletes what a login asked.
