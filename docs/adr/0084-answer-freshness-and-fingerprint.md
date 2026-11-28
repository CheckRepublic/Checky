# 0084. An answer is fresh while every note it names is current

## Status
Accepted. Refined by 0130, 0131, 0182, 0183 and 0214.

## Date
2026-11-28

## Context
A model thinker must not ask the model again for the same input. For `answer.agent` the input is a question plus whatever retrieval finds, which is the whole board. The runner starts a thinker only when its input notes or its fingerprint change.

## Decision
- Same input for an answer means: the same question note, the same version of the thinker, the same models, and every note the answer names is still current. Such an answer is kept with `ctx.keep` and no model is called. The answer stores `input_key` for this: the key of 0055 over the question.
  An answer with a cutoff tracks the frames of the graphs it names (0214).
- The answer to keep may be one that a later answer replaced. When the notes it names are current again, it is kept again. The current answer is tried first.
- An existing answer is offered for reuse on a similar question only when it has the same `input_key` basis: the same version and the same models.
- An answer has a `relates_to` relation to every note its spec names by id, and `derived_from` to the question and the same notes. The results of query blocks get no relation. A query reads the board when it is rendered.
- The fingerprint of the thinker is the sorted list of replaced notes that any answer to the current questions has shown, old answers included. The thinker reads the `answers` and `relates_to` relations with their history for this (`current_only=False`), because the relations of a replaced answer belong to a replaced run. When any question has a
  cutoff, the fingerprint also includes key graph frames (0214).
- Every question is handled the same way, saved or typed. The newest question is answered first.

## Consequences
- A replaced note of a kind that is no input of the agent still causes a run, through the fingerprint.
- The fingerprint does not change through the agent's own run, so one new question or one replaced note causes exactly one run.
- Relations to query results would never go away on the same answer id and would mark it stale for good. Leaving them out avoids that.
- A question whose view failed the check twice gets a failed answer note and is retried when its
  candidates are replaced (0182 and 0215).
- When replaced notes come back, the fingerprint has the value of an earlier run. The runner then selects that run again, with the answers it wrote (0130). No model is asked.
- A kept answer carries its `answers`, `relates_to` and `derived_from` relations into the new run, so they stay current.

## Alternatives rejected
- A fingerprint over all current notes of the board: correct, but it loads every note on every call of `checky ask`.
- A fingerprint of the stale answers only: it changes after the run, which causes a second run that does nothing.
- Re-answering every question on every run: one model call per question and run.
