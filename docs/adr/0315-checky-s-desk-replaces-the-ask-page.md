# 0315. Checky's desk replaces the Ask page

## Status

Accepted. Replaces the board beside the page (0284, 0288), "Open as page" (0284) and the Ask page as the place of every question (0285, 0291). Keeps the chat of 0285 and 0310.

## Date

2026-11-29

## Context

The product owner on 2026-11-29, with a screenshot of the board: "When it opens its side it is a bit weird:
he stays so small and the chat is suddenly at a strange place top left. Design this properly." And: "When
you press 'Open as page' the chat is gone and you are in this old Ask view that we wanted to delete."

The board took the right 60 % of the window and was not modal. The bubble had to stay beside it (0288),
so it ended up in the top left corner, and Checky stood small at a box of the dimmed page.

## Decision

- **The desk.** An answer opens one sheet from the right, `min(1280px, 94vw)` wide and as high as the window,
  over the dimmed page (`CheckyDesk.tsx`, `desk.css`). Left: the chat column, `clamp(320px, 30vw, 380px)`.
  Its header is a band in the navy of the top bar, where Checky sits at 96 px with his name and "Ask me
  anything about <repo>.". Below it are folder tabs "Chat" and "History", then the chat. Right: the board, with the
  title, "Copy link", the close button and the view.
- **One Checky.** The companion glides into the seat of the header (`data-checky-desk-seat`, the anchor
  `desk` of the stage) and grows to its size while the sheet slides in. While the desk is open nothing of
  the page moves him (walks, presses, leads, drags, the notice), there is no bubble and no small line, and
  he does not stroll. Closing the desk (close button, Escape, a click on the dimmed page) lets him glide
  home. A callout in the view shows its sentence without his drawing.
- **Modal.** The page behind is `inert` and does not scroll. Tab stays in the desk. The focus goes to
  the field, and on close it goes back to where it was. When the bubble's field is gone, it goes to Checky.
- **The same chat.** The bubble and the desk show one `ChatPanel`: the thinking row, the disabled field,
  quick answers with "Try the full answer", the About chip of a box, errors. In the desk, his lines have no
  small face, and the reply whose answer is on the board says "On the board". The About chip stays when
  the chat moves from the bubble into the desk.
- **When.** Without an answer in the chat, a click on Checky opens the bubble as before. A full answer
  opens the desk, and a click on Checky then opens the desk with the last answer. "Show the board" opens it
  too. A chip that acts on the page ("Show me", "Show me around", a view name typed in the field) closes the
  desk first.
- **Sizes.** From 768 to 1023 px the desk is as wide as the window, with a 320 px chat and Checky at 80 px.
  Below 768 px it fills the window: a bar with Checky at 40 px, the switch "Chat" / "Answer" and the close
  button. The answer shows first when it arrives, and Checky sits at 64 px in the chat header.
- **No Ask page.** `/<repo>/ask?answer=<id>` redirects to `/<repo>?answer=<id>`, and `/<repo>/ask` to
  `/<repo>?desk=history`; the persona stays. On every page of a repository `?answer=<id>` opens the desk with
  that answer (`openAnswer`, no model) and `?desk=history` with the history. Closing the desk takes both out
  of the address (`history.replaceState`). "Copy link" copies the current page with `?answer=<id>`, the
  persona kept. `AskForm.tsx`, `actions.ts` (`askQuestion`) and `CheckyBoard.tsx` are deleted. The nav entry
  "Ask" is now "Questions" and leads to `?desk=history`; the footer and the start page list it.
- **History.** `GET /api/<repo>/questions` lists the saved questions and the viewer's own, each newest
  first, with the answer to open. It reads what the Ask page read: `askedQuestions` (the export, cut to the
  login), plus the answers of this server process that are not exported yet (`recentResults` beside
  `recallResult`, shown under `questionVisible` as `loadAnswer` does). It is a route because Next 16 runs
  server actions one after the other in the browser (0305), so the list would wait behind a running question.
- **Replaced notes.** The board names the replaced notes an answer still shows above its view, with a link
  to each, as the Ask page did ("2 of the notes this answer shows were replaced since it was written.").
  `ViewRenderer` draws it from `replacedNotes`, which only an answer passes.
- **The fixes of the review on main (0285, 0288, 0310, 0227), in the desk.**
  - Kept as on main: a read login gets no "Questions about this?" and no suggestion chips after a drop; a
    drop counts only boxes inside `main`; while a question of another repository runs, the field is
    disabled with "Still answering about <name>", the saved and suggestion chips are gone, his badge counts
    its seconds, and its reply opens nothing on this repository; the plain 429 text of nginx is his line in
    the chat; a block that loads says "Drawing this part…".
  - Moved to the desk: the tour and "Show me" close the desk when they start (and drop `?answer=` and
    `?desk=` from the address), and their light is no owner's, so closing the desk later leaves it. A full
    answer that comes during the tour does not open the desk: it waits in the chat with "Show the board",
    and he stays at the stop.
  - Not needed: `coveredByBoard` and the edge of the board in the "corner" place. The desk is modal and
    covers the page, he sits in its seat, and no box shows beside it.
  - With "a quick answer lights no box" (0310) and the desk over the page for a full answer, no reply walks
    him to a box any more. `pointAt` and the spotlight owner "mention" are removed.

## Consequences

- A question never leaves the page, and the answer, the chat and Checky are one thing on screen.
- The board covers the page, so a reply that names a box no longer walks him there while the desk is open.
  A quick answer does not either (0310): no desk opens for it, so nothing would end the light of the box.
- `scripts/test-ask.mjs` (CI: `pnpm test:ask-regression`) fetched the HTML of `/sample/ask?answer=<id>` for
  its view tests. That address now redirects. The tests now call the server action `openAnswer` as the
  desk does (its id from `.next/server/server-reference-manifest.json` of the build) and turn its RSC
  payload into HTML: server components are HTML elements there, `AppLink` is written as `<a>`, other client
  components show what they were handed. This found the missing notice of replaced notes (see above).
  All 7 tests pass; the constrained timeline test passes since main checks the violation on the page of
  the decision.
- Verified on the dev server with the fake command at 1440, 1024, 800 and 390 px, light and dark.

## Alternatives rejected

- Keep the board beside the page and place the bubble better: at 60 % there is no good place for a
  chat, and Checky stays small.
- Two Checkys (a large drawing in the header and the small one on the page): the product rule is one
  Checky (0261).
- A server action for the history: it waits behind a running question (see above).
