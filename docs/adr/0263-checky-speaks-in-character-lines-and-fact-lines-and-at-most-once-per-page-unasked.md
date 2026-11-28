# 0263. Checky speaks in character lines and fact lines, and at most once per page unasked

## Status

Accepted. Extends 0109 and 0261.

## Date

2026-11-28

## Context

Checky talks now (0261, 0262). The dashboard keeps measured content and model-written text apart (0109). A
figure with a voice can blur that: a friendly sentence that also names a number reads as a fact, whoever
wrote it. And a figure that talks and moves all the time next to numbers disturbs the reader.

## Decision

- Two kinds of lines, never mixed in one sentence. A character line is a few words in first person and
  states no fact about the code. A fact line carries a number or a link and comes from the board.
- The character lines are in one file, `src/lib/checkyLines.ts`: a list of variants per moment (greeting
  by the hour, hover, lead, arrival, a failed question and so on). `pickLine` picks one at random and never
  the one said last when there is another. A variant that names a count ("all three", "Four stops", "One
  more.") is used only when the count is right.
- The line about a page that opens his bubble (`PAGE_LINES` in `src/lib/checkyGuide.ts`) is fixed text
  about the view. It names no number and carries no mark.
- A briefing mood has a few lead words (`MOOD_LEADS`). The mood is computed from the board, so these words
  may hint at it.
- A reply to a request carries a mark under its text: "from the board, no model" or "a model chose the
  blocks, facts from the board". A character line alone carries none.
- Presence:
  - He moves only with a cause, and he speaks unasked at most once per page.
  - He never covers the thing he points at. The bubble opens toward the free side and closes on Escape and
    on a click outside.
  - At phone widths and with `prefers-reduced-motion` he does not walk. He is in his place at once.
  - He is a button for the keyboard. Enter opens the bubble, and his replies are announced to screen
    readers.
- A looping drawing plays one cycle (2.4 seconds) and then stands still: the companion switches to the
  still copy (0225), so he does not fidget next to numbers. The walk and the thinking drawing run as long
  as he walks or thinks.
- Voice input and output wait until after the deadline.

## Consequences

- A new line or variant is an entry in one file, and reading that file shows all he can say in character.
- What he says about the code has a mark and comes from the board. The rest is his character.
- A reader who does nothing hears at most one line per page.
- The repeating scenes that 0225 named as a possible disturbance stop after one cycle at the companion.

## Alternatives rejected

- Lines written by a model at run time: a character line must never state a fact about the code, and a
  model call per hover costs time and money.
