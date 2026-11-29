# 0329. The Decisions page opens with the agenda for the team meeting

## Status

Accepted. Builds on 0325.

## Date

2026-11-29

## Context

The team agreed on a morning in three steps: read the briefing, follow one topic down to its details, then
prepare the team meeting. A decision that Checky finds in the code is nothing a reader accepts alone with one
click: the team says whether it was intended. The briefing had a row "decisions were made in code" with the
action "Open the agenda", but the Decisions page showed the history from the oldest decision on, the rules and
the drift. It had no agenda.

## Decision

- The Decisions page opens with the panel "Agenda for the team meeting", above the key figures.
- A point is drift that runs against an earlier decision (against a stated goal before a draft, at most three),
  or a decision found in the code that is dated inside the period (at most five). A draft that restates another
  decision or that a reviewer has judged is no point.
- The new decisions stand in this order: the one that rests on the most sources first, then the newest.
- A point shows the title, what was decided, the reason a pull request states, the kind and the day, and the
  action "Open the brief", which opens the page of the decision with its sources.
- The period is the one of the briefing (search param `since`), with the same switch. The action of the
  briefing row keeps the period and jumps to the agenda. Without facts for a period the newest drafts stand
  there.
- "Copy agenda" copies the points as plain text with the address of each, for a message or a meeting note.

## Consequences

- The demo has a page for its third step.
- The agenda shows decisions only. Other topics for the team (a rule break, a large change) stay on the
  briefing.
- The points beyond the limits stay in the history and in "Drift against decisions"; the panel says how many.
