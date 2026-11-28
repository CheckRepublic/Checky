# 0182. A question without an answer is remembered, and a refusal costs only its question

## Status

Accepted. Refines 0084 and 0123.

## Date

2026-11-28

## Context

answer.agent let a `ModelRefused` (a refusal, a stop at max_tokens) leave its loop, and the runner threw
away the whole batch, also the good answers. A question that got no answer was asked again on every later
ask, with one routing call and up to two model calls each time, without end.

## Decision

- `ModelRefused` is caught per question. The run records it with `ctx.reject` and goes on with the next question.
- A question without an answer (a refusal, or a view that failed the check twice) gets an answer note without
  blocks: title "No answer could be built for this question", `blocks` empty, `error` with the reason,
  `input_key` as usual. It has an `answers` relation to the question and no `relates_to` relation. It is derived
  from the question and the candidates of the attempt. A hash of their IDs keeps attempts with
  different candidate sets in separate notes (0215).
- The keep rule holds for it: it is kept, and nothing is asked again, while the version, the models and its
  candidates stay current. When a candidate is replaced, the fingerprint changes and the question is asked again.
- Such a note is never reused for another question.
- `ModelUnavailable` and `BudgetExceeded` pass to the runner, after the answers written so far.

## Consequences

A view shows "no answer" with the reason for such a note (docs/views.md). `checky ask` returns the note and
reports `payload.error` as `error`, and the Ask page says "No answer yet" with the reason. A failed question
costs its calls once per state of the board, not on every ask.

The run that could not answer a question has a rejection, so it is recorded as `partial` (0151) and the next
invocation runs the thinker again. That run keeps the note without a model call and ends as `done`.

## Alternatives rejected

A rejection only: it lives in the run record, and the next run asks again. Keying the failure on all
questions: every new question would retry every failed one.
