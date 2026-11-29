# 0288. Checky and his bubble give way to his board

## Status

Accepted. Extends 0283, 0284 and 0285.

## Date

2026-11-28

## Context

The board (0284) takes the right 60 % of the window on a desktop and is a sheet from below on a phone.
The parts built for it met in the browser and got in each other's way:

- The chat bubble at his seat reached about 60 px over the left edge of the board and hid the start of
  its title.
- The spotlight (0283) lay over the open board, because both had z-index 39 and the ring came later in
  the page.
- A box Checky stood at, or walked to for a reply that names it (0285), reached under the board. He
  stood in its top right corner, over the board, and the bubble was far from him.
- On a phone the open chat lay over the top of the sheet: its title, "Open as page" and the close button.
- For a question about a box the board title was the whole text sent to the command, with the box
  context in it, when the answer's title repeats the question (the test command does).

## Decision

- While the board is open beside the page, its left edge is the right edge for his bubble, when the
  bubble fits there. The stage reads the board's width, not its box, because the board slides in.
- A box he stands at in its corner counts only as far as it shows beside the open board. When the board
  opens or closes he glides to that corner (`boardMoved`), and the bubble is placed again.
- The spotlight lies under the board (z-index 38). The ring stays inside the width of the window, so a
  box as wide as the window does not make the page scroll sideways.
- On a phone a reply, and "Show the board", close the bubble, so the sheet shows. A tap on him brings
  the chat back. A window without room for the bubble beside the board (between a phone and about
  940 px) does the same when the board opens.
- The board shows the typed question in place of the text sent for a box, when the title repeats it.
- A line Checky says about a box after a drop carries no mark, like the box lines of the tour (0287): it
  can quote model text of the box.
- The answer redirect of the stage (`answerComes`, `arriveWith`, `redirectTarget`, `ANSWER_WAIT_MS`,
  `NO_ANSWER`) is removed. Nothing used it after 0284.
- Later, after a review: a box all under the board (a right-hand panel) left him standing on the answer.
  Now he never stands right of the board's edge; at such a box he waits at that edge. A reply does not
  walk him to a box the board covers (`coveredByBoard`, from the board's width, as the board opens one
  render after the reply). The tour and "Show me" close the board when they start, and the light they
  set is no owner's, so closing the board later does not end it. A reply during a stop leaves him and
  the light at the stop. A drop counts only boxes of the page (`main`), not the panels of an answer on
  the board, whose ring would lie under it.

## Consequences

- On a desktop the chat, Checky, the lit box and the board are all in view at once.
- On a phone and a narrow tablet the reader sees one thing at a time: the chat or the answer. On a
  phone the reply does not walk him to a box it names: the sheet covers the page.
- After a drop on a phone, the reply closes the bubble, and with it the "About" chip of the box.

## Alternatives rejected

- A narrower board: the answer views need the room.
- The board under his bubble on a phone, with a top margin as high as the bubble: the bubble grows with
  every message.
