# 0291. The top bar has no Ask field; one asks Checky

## Status

Accepted. Refines 0289 and 0285.

## Date

2026-11-28

## Context

The top bar had a field "Ask Checky about <repository>" that looked like a search bar. Since 0285 a click
on it opened Checky's chat. So there were two ways into the same chat, and the field took the room next to
the logo that is now Checky's seat (0289). The product owner decided on 2026-11-28: no search bar, at least
none that asks Checky. Whoever wants Checky goes to Checky, the main character.

## Decision

- `AskPill` is removed. The first row of the top bar is logo, Checky's seat, a free middle and the icon
  items.
- A click on Checky opens his chat, as before. `data-checky-ask` is gone, and the companion no longer
  takes over a click on such a field.
- The Ask page stays. It has no chip in the second row; Checky's chip "All questions" and "Open as page"
  on his board lead there.

## Consequences

- One way to ask: Checky. The top bar is calmer and the seat has room on a phone.
- Someone who looks for a search field finds none. There was no search behind the field before either.
