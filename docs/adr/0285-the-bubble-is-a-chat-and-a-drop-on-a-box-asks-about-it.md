# 0285. The bubble is a chat, and a drop on a box asks about that box

## Status

Accepted. Replaces in 0262 the bubble with one question and no earlier ones, and the rejected alternative "a chat history inside the bubble". Works with 0283 and 0284.

## Date

2026-11-28

## Context

The product owner decided on 2026-11-28: Checky's bubble is a chat with a history and follow-up questions,
it shows that he thinks, the answer view opens on his board (0284) and the page does not change. Dropped on
a box (0283), he explains the box and the next question is about it. Bugs he saw: after a question only
the drawing thought, the bubble showed nothing and the send button stayed active, and a question switched
to the Ask page.

## Decision

- `useCheckyChat` (`src/components/checky/useCheckyChat.ts`) holds the chat of each repository: the
  messages as text, one running question, and the board. The messages live in the `sessionStorage` of the
  tab under `checky:chat:<repo>`, so they survive page changes and a reload. A `ReactNode` cannot be
  stored: the views of this tab stay in memory, and "Show the board" on an older reply calls
  `openAnswer` again (no model).
- One question at a time. While it runs, the field and the send button are disabled, a row with his face
  shows a line of `thinking` (`src/lib/checkyLines.ts`) that changes every 2.5 s, and he has the thinking
  drawing. When he is done, the focus goes back to the field if the page had it.
  Later, after a review: this holds across repositories. While a question of another repository runs, the
  field is disabled with "Still answering about <name>", the saved-question and suggestion chips are
  gone, and his badge counts its seconds; before, a question sent there was dropped without a word. Its
  reply waits in the chat of its repository and opens no bubble on the other one.
- A reply is his sentence in the chat with the chip "Show the board", and the board opens with the view.
  A reply that names a box of the current page (`matchBox` on the mentions, else on the reply) makes him
  walk to that box and put it in the spotlight. When the board closes, the spotlight goes and he walks back.
- A failure is his reply in red, with the error text of the action. The field gets the question back.
- A reply that arrives after a page change or a click outside opens the bubble again (on a page of the
  same repository only). The board belongs
  to the page: it closes on a page change, the chat stays.
- A saved question is a chip of the empty chat. It shows the stored answer in the chat and on the board.
- Chips (saved questions, "Show me", "Show me around", "All questions") stand above the field while the
  chat is empty. "Start over" empties it, so they come back.
- Dropped on a box, he shows the thinking drawing for 1 s with the box in the spotlight. Then the bubble
  says `describeBox(box).line` with the mark "from the board, no model", then "Questions about this?",
  with three suggestion chips. A login that may only read gets neither "Questions about this?" nor the
  chips: every question would be refused in red. A chip "About: <title>" above the field shows that the next question
  carries the box (`askChecky` with `box: { title, context, page }`). Its x, a closed bubble or a page
  change ends that, and the spotlight with it. During a stop of the tour a drop changes nothing.
- Escape closes the board first, then the bubble. A click on the board does not close the bubble.
- The view on the board has its own Suspense boundary in the companion. The view streams from the server
  and can suspend. Without that boundary the one around the companion in the root layout hid him: his
  stage mounted again, he stood at his seat and the spotlight was gone (seen in the browser).

## Consequences

- No question changes the page. The Ask page stays the place of every question and is one chip away.
- The chat of one tab is gone with the tab. Another tab starts empty.
- The thinking lines and the questions about a box are entries in `checkyLines.ts`.

## Alternatives rejected

- The history in `localStorage`: it would outlive the session and show old answers of another export.
- Suggestion chips from a model: a chip must answer at once, and these three fit every box.
