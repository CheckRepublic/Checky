# 0298. A view cannot query who asked what

## Status

Accepted. Refines 0245.

## Date

2026-11-28

## Context

A question typed on the public dashboard is shown only to the login that asked it and to admins (0228).
`answer.agent` asks a model to build a view for a question and checks that view with `validate_view`. Since
0245, a query filter with a text value that no note of the kind has is refused with up to 8 values that exist,
and the agent sends that error back to the model for one more try. Every exported kind was queryable, and
`question` and `answer` are exported. So a question could steer the model to filter on `question.text`. The
retry prompt then held the texts of the questions of other logins, and the second view could repeat them to
the asker as plain words.

Retrieval already leaves these kinds out: who asks and what was answered is not evidence. The check of a view
did not. No feature of the Ask page needs a view of questions, answers or personas.

## Decision

- `views.PRIVATE_KINDS` holds the kinds that hold what readers asked: `question`, `answer` and `persona`.
- The check of a view refuses a query of one of these kinds with "kind ... holds what readers asked, so a view
  cannot query it", before it looks at the filter. So the error never lists values of these kinds.
- The kinds a query can read, in the prompt of the agent, leave these kinds out.
- Retrieval takes its excluded kinds from `views.PRIVATE_KINDS`, so the check and retrieval share one list.
- `run_query` stays as it is: the dashboard and the tests query every kind with it.

## Consequences

- A view of earlier questions, answers or personas built by a model is refused.
- A fitting earlier answer whose view queries one of these kinds fails the check when it is reused, so the
  agent builds a new view.
- A new kind that holds what a reader typed must be added to `PRIVATE_KINDS`.

## Alternatives rejected

- Keeping the kinds queryable and dropping only the value list for them: a view could still show the
  questions of other logins as a table.
