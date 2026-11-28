# 0300. Every question carries what the user sees on the page

## Status

Accepted. Extends 0284, 0285 and 0287. Keeps 0290.

## Date

2026-11-28

## Context

A question in Checky's chat ("what does this chart show?", "why is this so high?") refers to the page the
user is on. answer.agent saw only the question text. A question about a box squeezed the box text into
the question (`boxQuestion`), inside the 500 characters of a question, so the box lost most of its text
and the rest of the page was never seen. Pat wants Checky to see every value and graph of the page.

## Decision

- `checky ask ... --context <text>` takes the page as text, up to 4000 characters (longer is cut, lines
  kept, control characters removed). It is stored as `payload.context` of the question note, only when
  given, so a question without it keeps the payload and the id it always had.
- answer.agent gets it after its JSON input, under the heading "What the user sees on the page", with
  the instruction to relate the answer to it when the question refers to it ("this", "here", "the
  chart", a box), and to answer the question alone otherwise. Note ids still come only from the
  candidates. The system prompt and the version of the agent stay, so a question without context gets
  the same prompt, and kept answers are not built again.
- The routing (Jev) gets the first 300 characters of the context as `page`, only when there is one,
  so it can tell two pages apart before it reuses an answer. A question without context is never
  offered an answer to a question with context: that answer may be shaped by its page. Two questions
  without context reuse each other as before. The fake routing reuses only with the same `page`.
- A question about a box: the box goes first in the context, as `The user asks about the box "<title>"
  on the page <path>. It shows:` and its lines, up to 1500 characters, ending at the first blank line.
  The search for candidates gets the question plus that section (cut at 600 characters), as it got the
  box text when it was part of the question. The rest of the page is not searched: every module name on
  it would be an exact hit and crowd out the question. The marker text is defined in `askRun.ts`
  (`BOX_MARK`) and in `answer_agent.py` (`BOX_MARK`).
- The question text stays the typed question. `boxQuestion` is gone; `typedOfBox` stays for questions
  stored before.
- The page as text (`dashboard/src/lib/checkyPage.ts`, `pageContext`): `Page "<view>" at <path>`, then
  the boxes of `findBoxes()` in reading order, those in the viewport first ("In view:", then "Elsewhere
  on the page:"). One line per box, `- <title>: <line> | <line>`, the text `describeBox` reads (600
  characters per box), and each chart summary (`data-checky-data`, 0301) on a line of its own. At most
  4000 characters; the last box that does not fit is cut. The box a question is about is left out
  there, since it goes first. A chart that sits in no box (the period ribbon and the diff graph of the
  drift page) gets a line of its own, `- Chart: <summary>`, after the boxes of its group: no drop
  reads it, so only the page context can.
- `useCheckyChat` sends it with every question: `askChecky(repo, { question, persona, box?, page })`.
  The box text is read again from the element when the question is sent. `runAsk` passes it as one
  word, `--context=<text>`, so a page text that starts with a dash is no option.

## Consequences

- Checky can answer about what is on screen, including the data of charts, without a longer question.
- A title of the answer view may repeat a number of the page: the question note, now with its context,
  vouches for titles, as the box text in the question did before. Texts and callouts still need a note.
- A question note is up to 4000 characters larger. The full-text index reads summaries only, so the
  search does not change.
- `scripts/fake-ask.mjs` takes `--context` and says in its callout how many characters it got and which
  box came first, so a check in the browser sees the context arrive.

## Alternatives rejected

- A longer question limit: the question would mix what the user typed with what the page shows, and the
  answer title and the saved question would carry the page.
- The whole page in the search: it floods the candidates with every module the page names.
- Never reusing an answer for a question with context: Jev can tell from the page head whether the
  question needs the page at all, and most questions do not.
