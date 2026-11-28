# 0284. Checky answers in his chat and shows the answer view on his board

## Status

Accepted. Replaces the redirect of a question from the bubble in 0262. Extends 0108 and 0228.

## Date

2026-11-28

## Context

A question from Checky's bubble ran `askQuestion`, and its redirect took the reader to the Ask page (0262).
The product owner decided on 2026-11-28: the bubble is a chat, the answer view opens as a large panel
"Checky's board" over the current page, and the page does not change. A question can be about a box of
the page, which Checky was dropped on.

An answer is a view spec that the async server component `ViewRenderer` draws. Its blocks import client
components (charts, the module map, `BlockBoundary`).

The Next.js 16 docs on `use cache` (section Serialization) say that return values use the serialization
of client component props: "you can return JSX elements but cannot accept them as arguments". The
deciding evidence is a test on the dev server (Next 16.4.6). A server action returned `<ViewRenderer>` of
a stored answer to a client page. Without any import of the views in a server component of that route,
React failed with "Could not find the module .../BlockBoundary.tsx#BlockBoundary in the React Client
Manifest". With `import "@/components/views/ViewRenderer"` in `app/[repo]/layout.tsx`, the same call
drew the whole view, charts included, without an error. Without the import again, it failed again.

## Decision

- `src/lib/askRun.ts` holds what a question needs, once: `runQuestion` (login, role, the text, the
  repository, a busy repository, the limits, the command, the owner of its notes, `publicError`), and
  `loadAnswer`, which reads an answer and what its view needs as the Ask page did. `askQuestion` and the
  Ask page use them, with the same behaviour and the same redirect.
- `askChecky(repo, { question, persona, box? })` and `openAnswer(repo, answerId, persona)` in
  `app/[repo]/ask/checkyActions.ts` return `CheckyReply`: the answer id, the question, the title, the
  reply, the mentions, the address on the Ask page, and the rendered view (`ReactNode`). An error comes back as
  `{ ok: false, error }`. `openAnswer` needs a login, not the right to ask, like the Ask page.
- The reply is the answer's own words: the sentence of its first `MascotCallout` (its text, else the
  summary of its note), else its first `Text`, at most 3 sentences and 320 characters. Without either,
  the reply is the title. Mentions are the modules, finding titles, decision titles and topic titles
  of the notes the view cites, at most 12.
- A question about a box goes to the command as `About the box "<title>" on the <page> page, which shows:
  <context>. Question: <question>`. It stays within the 500 characters of a question. The context is cut
  first, then the title, and without room only the question is sent. The typed question is checked first,
  so an error names what the reader typed.
- `app/[repo]/layout.tsx` imports the views, so every page of a repository can show a returned view.
- `CheckyBoard` (`src/components/checky/CheckyBoard.tsx`, `board.css`) is the panel. On a desktop it
  takes the right 60 % of the window, under the top bar while the bar is in view. On a phone it is a
  sheet from below. It is not modal, so Checky can show a box of the page next to it. It lies below the
  Checky layer (z-index 39 under 40), so Checky and his bubble stay in front. While Checky thinks, it shows
  quiet shapes and no spinner. The close button closes it, and so does Escape. While his chat is open,
  the companion handles Escape: the first one closes the board, the next one the chat. "Open as page"
  opens the Ask page. A callout in the view shows its sentence without the drawing: there is one Checky.

## Consequences

- The Ask page and the chat share every check and limit. A change to them is one change.
- The board works on the pages of a repository only. The start page and the login page do not import
  the views.
- Only the dev server was tested. A production build should be checked once with one question on the board.
- The question note keeps the full text with the box, so the Ask page lists it with the box context.

## Alternatives rejected

- A page `/[repo]/ask/board` without the page frame: the root layout would mount a second Checky.
- An intercepting route: it changes the address. Not tried.
- A client renderer for the view spec: there is none, and the blocks read the export on the server.
