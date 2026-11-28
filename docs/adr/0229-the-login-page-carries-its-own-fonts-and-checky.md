# 0229. The login page carries its own fonts and Checky

## Status

Accepted. Extends 0225 and 0228.

## Date

2026-11-28

## Context

The login page was a plain card with the word "checky" and a password field. It did not look like the
dashboard behind it, and Checky was missing. The proxy of 0228 lets nothing but `/login` through before
a login: no font file, no image, no script chunk. So the page cannot load the drawings in `public/checky`
or the fonts that `next/font` serves.

## Decision

- `src/lib/loginPage.ts` writes the page. It reads two IBM Plex Sans files (400, 700) and Checky's
  drawings once when the module loads and puts them into the page as data URIs, with the favicon. A
  logged-out browser makes one request: `/login`. A missing file costs the font or the drawing, never
  the login.
- The page uses the colour tokens of the app (`globals.css`), in light and dark.
- Checky walks along a line on the page and reacts to the form: it covers its eyes while a password is
  typed or shown, thinks while the form is sent, says "oops" after a wrong password, naps after too many
  tries, and looks confused when the form could not be read. A speech bubble says the same; it is
  hidden from screen readers, because the form says it already. With reduced motion Checky stands still.
- Two new moods, `walk` and `shy`, join the page states of 0225 and are drawn by `scripts/build-checky.mjs`.
- The form has a button that shows the password, and the submit button says "Checking…" while it waits.
- The look: CHECKY in capitals, as large as the screen allows, the Y in the blue of the app, a dot grid
  and a soft glow behind it, and the line "Notes about a codebase, each one traced to a line of code."
  Checky walks on top of the letters. The password field and its button sit in one row below.
- The runtime image copies `src/fonts`, because the page reads the fonts at start.

## Consequences

- The page is about 150 KB, most of it fonts and drawings. It is sent with `no-store`, once per login.
- A change of Checky's drawings needs no change of the login page: it reads the generated files.

## Alternatives rejected

- Two other looks were built and compared on the real page: the board of notes with a running trace
  behind a card with Checky on it, and a code file with a scan line and the headline "I read the whole
  codebase. You read the notes." The team chose the big letters.

- Let the proxy pass `/checky/*.svg` and the fonts before a login: a hole in the rule "nothing behind the
  login without a login" for a small saving.
- Load fonts from Google Fonts: an outside request on every login and a dependency the dashboard does not
  have.
- Move Checky with CSS only: it cannot turn at the edges, pause, or react to the form.
