# 0302. Checky walks to the most notable box of a page and says why

## Status

Accepted. Extends 0263, 0283 and 0287.

## Date

2026-11-28

## Context

Checky only spoke on a page when asked, when he led there, or with a mood lead on the briefing. He
should react to what a page shows: a measure that got worse, a red verdict, a new rule break. A model
would make him wait and costs money; the pages already know the tone of their marks.

## Decision

- Marks state their tone in `data-checky-tone`: `worse`, `alert`, `better`, `same` or `new`. `ToneBadge`
  sets it from its urgency (red is `alert`, green `better`, muted `same`, yellow none); a caller that
  knows more passes its own (`DirectionMark` says `worse`). The ledger pills say `worse`, `better`, `same`.
  A key figure says `new` on its count of new rule breaks above zero, and `alert` on its usual value (or
  its hint) when the figure is marked to watch. A red badge without a tone reads as `alert`, a yellow one
  as a weaker `warning`.
- `src/lib/checkyNotice.ts`: `seeBox` reads the visible marks of a box and the lines of the row around
  each (table row, list item, figure); `pickNotable` (pure) takes the heaviest mark (worse 5, alert and
  new 4, warning 2, better and same 0), the box higher on the page on a tie. A mark that counts zero, a
  bare red number and "new" at zero weigh nothing. Nothing weighs: no box, he says nothing.
- The sentence is built from the row's own words, without a model and without a mark under it (it can
  quote a verdict of the decision model): 'Heads up: "Modules inside a cycle" got worse, 0% to 14%.'
  The leads are `NOTICE_LEADS` of `checkyLines.ts`, one per tone. At most 200 characters, no em dash.
- `useCheckyNotice`: once per page path per tab session (sessionStorage, with an in-memory fallback),
  after he arrived and 1.2 s more (3.5 s after a lead, so his arrival line is read to its end first),
  unless it is the greeting page, or a tour, a walk, a drag, his
  bubble, his board or a question has him. Input during the wait (a press, a key, the wheel) calls it
  off. He scrolls the box into view when its top is not, walks to its top right corner, puts it in the
  spotlight and says the line for 6 s. Then the ring goes and he walks home, unless the pointer is on him.
- A click on him while he stands there runs the drop flow (0283): "Questions about this?" with the box
  as the About chip. The box's `data-checky-say` is set for that one call, so the chat repeats his line.

## Consequences

- A page gets a reaction by marking its tones; no page lists what is notable.
- The page is remembered only once he spoke, so an interrupted look comes back on the next visit.
- The drift page leads to its red verdict, the briefing to its first worse ledger row. Pages without a
  worse, red or new mark (findings, topics) keep him quiet.

## Alternatives rejected

- A model picks the box and words the line: slow, paid, and the line would need a model mark.
- Colour classes as the signal (`text-destructive`): they style, and change with a redesign.
- A filler line when nothing is notable: it would teach the user to ignore him.
