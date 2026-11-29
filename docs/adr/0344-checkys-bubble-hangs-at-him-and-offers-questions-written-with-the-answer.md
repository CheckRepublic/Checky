# 0344. Checky's bubble hangs at him and offers questions written with his answer

## Status

Accepted. Refines 0285, 0320 and 0324.

## Date

2026-11-29

## Context

After a drop on a box, the product owner saw four problems in Checky's bubble:

- "Start over" took a whole row at the top by itself.
- No button there opened his desk, the large chat beside the page.
- The three questions under the answer were always the same ("Why does this matter?", "What changed here?",
  "What should I do about it?"), whatever the box was about.
- The bubble stood far from Checky, as if pushed into the lower corner. The placement tried to put it
  beyond the box he stands in. Below a tall box there was no room, so the window pushed it up again. It
  then landed between the box and the bottom of the window, far from him, with its tail pointing at nothing.

## Decision

- The top row of the bubble holds the "About" chip of the box on the left, and "Start over" and a button
  "Open the big chat" on the right. The button opens his desk with this chat. The "About" chip is no longer
  above the field in the bubble. The desk keeps it above its field.
- "Questions about this?" is a small line above the questions, not a message with his face. The questions
  stand one per row, so a long one reads whole.
- `checky explain --questions` asks the model for three questions the reader may ask next, in the same
  request as the answer. They are specific to the box (an item number, a module, a number behind the box),
  and they do not ask what the answer already said. The dashboard asks for them on a drop and on a notice,
  also when a box without sources falls back to the short line. A question asked in this chat is not
  offered again. The fixed questions stay only for an answer that no model wrote.
  The questions ask only for what the sources of the box answer in full: never for items the sources do
  not list, such as the rest of a count. In a first test the model asked "What were the other two merges
  without an approval?", and the answer could not name them.
- The placement weighs how far the bubble hangs from him: each pixel beyond the usual gap weighs twice a
  row of the bubble. Being at him now beats keeping the box he stands in clear, so the bubble opens right
  above or below him, with its tail at him.
- With a box named in the "About" chip, the field says "Ask a follow-up question" instead of repeating the box.

## Consequences

- The bubble is shorter by about two rows, and it reads as his.
- The bubble may now cover part of the box he explains, also at a stop of the tour. The spotlight still
  marks the box.
- The questions cost nothing extra in time: about 30 more output tokens in the answer request.
