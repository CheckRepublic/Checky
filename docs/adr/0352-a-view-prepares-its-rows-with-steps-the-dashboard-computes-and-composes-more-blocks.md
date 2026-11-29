# 0352 A view prepares its rows with steps the dashboard computes, and composes more blocks

Status: accepted
Date: 2026-11-29

## Context

After 0345 a view could draw the entries of a list as a table, a chart or tiles. It could not shape them:
no filter, no order, no top rows, no change between two numbers. Every table showed all rows in the order
of the payload. The board also had one layout, blocks below each other, and no way to set a number against
its baseline. A reader called the boards underwhelming. A second cause of weak answers: the notes that hold
the measured facts as lists (`module.facts`, `team.harmony`) were often not among the candidates, because
their summaries share no word with a question.

## Decision

- `prepare` on `Table`, `Chart`, `Cards` and `Compare`: filter, derive (`diff`, `sum`, `ratio`,
  `pct_change`), group with aggregates, sort and limit. The view names the steps, the dashboard computes
  them on the rows. The model still writes no number.
- New blocks: `Compare` draws a from and a to per line with the change between them. `Columns` puts small
  blocks side by side, `Section` gives blocks a heading.
- `Table` takes `show`: a column as a bar beside its number, as a pill, or as a change with its arrow.
  `Cards` take `compare`. `Chart` takes a list in `y` and draws one small chart per field.
- The newest note of each facts kind is always a candidate. One the search did not rank high carries the
  short form of its data: its lists and their fields, at most 2,600 characters.
- The prompt describes how a view is built from the top: the answer, the few numbers, one picture, the
  detail.

## Consequences

- A question such as "which modules carry the most risk" gets a ranking: filtered, sorted, cut, with bars.
- The prompt grows by about 8,000 tokens for the standing facts. Measured on Artemis with Opus at low
  effort: 17 seconds and 0.17 USD per answer, against 0.11 to 0.14 USD before.
- The version of answer.agent is 1.6.0.
- A derived number is computed by the dashboard, so it is right for its inputs. The model can still name
  the wrong two fields. The caption names the fields, and the steps are in the spec of the answer.

## Alternatives rejected

- The model writes HTML or computes the numbers itself. The numbers could then be wrong without a trace,
  and the style of the board would drift from the page.
- A loop of tool calls in which the model queries the board. It needs a model gateway that keeps several
  turns, and every turn adds seconds to an answer a person waits for (limit 45 seconds). Left for later.
