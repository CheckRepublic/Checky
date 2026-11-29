# 0335. Follow-ups keep the chat, and answers lead to their place

## Status

Accepted. Extends 0283 (the spotlight), 0284 (Checky's chat), 0300 (the page context) and 0310 (the quick answer).

## Date

2026-11-29

## Context

Two gaps in Checky's chat:

- A follow-up such as "and why?" or "the second one" reached the full answer without the earlier turns. Only the
  quick answer read the chat (`--history`, 0310), so the full answer did not know what "it" was.
- An answer names modules, findings and decisions, but the reader had to find their pages by hand.

## Decision

- **The chat reaches the full answer.** `questionContext(page, box, history)` in `lib/askRun.ts` puts a section
  "Earlier in this chat, newest last:" between the box and the page.
  - The order is box, chat, page. The box stays first, because `answer.agent` reads it from the head of the
    context up to the first blank line (0300).
  - The chat section holds at most 1,500 characters. Whole lines go oldest first; the last two lines (the
    previous question and its reply) always stay.
  - The context keeps its limit of 4,000 characters (`MAX_PAGE_CONTEXT`). Only the page is cut, never the box
    or the chat.
  - `askChecky` cleans the history once. The full answer gets the context with the chat. The quick answer keeps
    the context without it, as it reads the chat from `--history` already.
- `answer.agent` has `HISTORY_MARK = "Earlier in this chat"`, the same text as in `askRun.ts`. One sentence in
  the page section of the prompt tells the model to resolve "this", "it" and "the second one" from that section
  first. A question without a context keeps its prompt. The version stays 1.3.12, so kept answers are not checked
  again.
- **"Take me to".** `lib/answerTargets.ts` (server only) gives a full reply up to 3 targets `{label, href, box?}`
  in the reading order of its view:
  - a module of a GraphFocus or ModuleMap block, and the module subjects of other cited notes, when the module
    is in the module graph: `/<repo>/map/<module>`;
  - a cited finding of the finding index: `/<repo>/findings/<id>`;
  - a cited current decision (kind `adr`, the set the decision page loads): `/<repo>/adrs/<id>`, box "Decision".

  Only notes of the export count. Any error gives no targets and never costs the answer. A quick answer has
  none, as it has no view.
- Each reply with targets shows up to 3 chips "Take me to <label>" (`takeMeLabel`, names over 40 characters are
  cut). Targets read back from session storage are checked again: a string label and an internal address only.
- A click closes the bubble or the desk and takes the answer out of the address. The router goes to the target
  with the persona kept. On arrival:
  - the page is marked as noticed (`remember` of `useCheckyNotice`), so his own walk to a notable box (0302)
    does not pull him away;
  - once he stands still he finds the box: the one the target names, else `mainBox()`, else the first section
    of the page, else its headline;
  - he scrolls to it, lights it under the spotlight owner "go", walks to its corner and says a line of `found`
    ("Here it is.", "Found it.", "There you go.", "Right here.").

  The next click, key press or page change ends the light. A target on the open page only walks him to the box.

## Consequences

- No browser test ran for either part. Checked: tsc, eslint, the dashboard tests and `tests/test_ask_command.py`,
  with a new test that the chat reaches the prompt after the box and that the search still reads only the box.
- The search does not read the chat. `_candidates` searches with the question and the box, so "and why?" finds
  few notes. The model understands the reference, but it may not be able to show the note, because note ids come
  only from the search results.
- The chat holds only the reply text of each turn, 1 to 3 sentences, without the title or the mentions of its
  view. "The second one" resolves only when the reply sentence lists the items.
- Without a box, the 300 characters the routing reads to decide on reuse now start with the chat, not with the
  page name. Reuse gets more careful: an "and why?" no longer reuses an answer from another chat. On a private
  dashboard, that chat text can reach the routing of another login's question, as page text could before. On the
  public dashboard it cannot: the chat never saves a question, and only saved ones qualify there (0228).
- Topics are not targets.

## Alternatives rejected

- The chat after the page: the page can fill the 4,000 characters, and the last turns would be cut first.
- A decision as `/<repo>/adrs#adr-<id>`: on the list its row is not a box, so Checky would light the wrong thing.
  The page of one decision has a "Decision" panel.
- Matching a box by the label of a target: a module named like `checky.metrics` would light the "Metrics" panel
  of its own page.
