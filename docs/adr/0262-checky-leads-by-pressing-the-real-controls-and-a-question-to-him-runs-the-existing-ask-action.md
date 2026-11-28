# 0262. Checky leads by pressing the real controls, and a question to him runs the existing ask action

## Status

Accepted. Extends 0108 and 0261.

## Date

2026-11-28

## Context

Checky (0261) takes the reader to a view or to the proof of a finding, and he answers what the reader
types. The dashboard already has a control for each of these: the navigation, the tabs of a finding, and
the Ask page. Its server action `askQuestion` does all a question needs: the role check, the limits, the
command, and on success a redirect to `/<repo>/ask?answer=<id>` (0108, 0228).

An answer is a view, not chat text. 10 of the 12 stored answers hold a `MascotCallout` block with the one
sentence for Checky, and the notes behind these callouts are of five kinds (`finding.ranked`,
`history.cochange`, `topic`, `judgment`, `drift.verdict`). Only the answer view fits all of them.

## Decision

- `press(control)`: Checky walks to a link or tab and hops on it, the control flashes in the brand yellow
  (`--cta`), and then its real `click()` is called. The control does what it always does. No routing logic
  is copied. One exception: when the briefing page has no led link, "Show me" hops on the navigation item
  "Findings" and opens the address of the finding, which the route below gives.
- A link or button with `data-checky-go` is led by Checky when the user clicks it with the plain left
  button. The click is held, he presses the control, and the real click goes through once. A click with a
  modifier key or the middle button is not held. Without motion (phone width, `prefers-reduced-motion`) a
  link to another page is not held either.
- `data-checky-go="<name>"` with an element `data-checky-target="<name>"` on the same page does not
  navigate. He walks to that element and stands inside its top right corner. `data-checky-say` on the
  target is the line he says there.
- The chips of the navigation carry `data-checky-nav="<id>"`, so he finds them. The sentence link of
  `MascotCallout` carries `data-checky-go`.
- The field in the top bar reads "Ask Checky about <name>". It stays a link to the Ask page, so it works
  without JavaScript. With the companion running, a click opens his bubble with the focus in its question
  field. Until his data for the repository is loaded, the click still opens the Ask page. The Ask page has no
  other item in the navigation, so his bubble carries the chip "All questions" that opens it.
- `matchView` (`src/lib/checkyGuide.ts`) reads the typed text. A view name, also with "go to" or "show me
  the" in front, presses that navigation item. Anything else is a question.
- A question calls `askQuestion` unchanged, with its role check and its limits. While it runs Checky
  thinks and counts the seconds, and the reader can close the bubble and keep reading. On failure the
  bubble shows the error text of the action.
- His reply to a question is the answer view on the Ask page: the action redirects there, and he arrives
  at the answer. The Ask page stays the place of the full answer and of the earlier questions. When the
  reader went to another page while the question ran, Next drops the redirect. Checky then says that the
  answer is ready and offers a chip that opens it.
- `GET /api/<repo>/checky?persona=<id>` gives the bubble its chips. It is read-only, has the login check of
  `/api/<repo>/stamp` (0241) and answers `CheckyInfo` (`src/lib/checkyTypes.ts`): whether this login may
  ask, whether the start page shows a briefing, the finding the briefing names first, up to three saved
  questions with the ids of their answers, and the stops of the tour.

## Consequences

- A change to a link, a tab or the ask action reaches Checky without a change to him.
- He can lead only to what has a control or a target. A new one is one attribute.
- Without the companion a `data-checky-go` link is a normal link.
- A saved question opens its stored answer at once, without a model.
- A login without the right to ask gets no question field, and Checky says so. The action checks the role
  again.
- The bubble holds one question at a time and no earlier ones.

## Alternatives rejected

- A chat history and an answer view inside the bubble: an answer is a view on a page of its own, with an
  address that can be reloaded (0108).
- A new server action for questions: the role check and the limits would exist twice.
