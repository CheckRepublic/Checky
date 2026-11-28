# 0289. Checky sits next to the logo and walks from there

## Status

Accepted. Replaces the dock and the place as his home of 0261.

## Date

2026-11-28

## Context

In 0261 a page offered Checky a place (`data-checky-perch`), and without one he stood in a dock at the
bottom right of the window. So he jumped between pages: from the hero of the briefing to the dock and
back. Pat saw four faults with it. He jumped instead of walking when the user went to the briefing. A
second click on "Show me" started his walk again, so he jittered and said a new line. In the tour he went
back to the bottom right after he had pressed a tab. And he looked like a different figure on every page.

The product owner decided on 2026-11-28: Checky has one home seat, right next to the CHECKY logo in the
top bar. When the bar is scrolled away he sits fixed in the top left corner of the window. From there he
jumps to tabs and boxes and comes back. The dock is gone, and a place on a page holds him no longer.

## Decision

- The top bar has an empty seat after the logo (`<span data-checky-home>`): 48 px from 640 px of window
  width, 32 px below. "home" in the stage (`src/components/checky/stage.ts`) is this seat.
- Below 420 px of width the logo and the gaps of the bar are a little smaller (the logo 24 px high, 20 px
  below 375 px), so the seat fits next to the round Ask button. From 360 px up nothing in the bar overlaps.
- When more than half of him leaves the window (the bar or the box he stands at is scrolled away), he
  glides to the corner seat after 300 ms: fixed, 8 px from the top and the left edge, 48 px (40 px on a
  phone). When it is back in view he glides back. The glide is a walk of at most 420 ms. Not while the
  user types in his bubble: a phone keyboard scrolls the page.
- A place of a page (`data-checky-perch`) is collapsed while the companion runs (`display: none`), so the
  page shows no second Checky and no hole. It still gives him the mood of the page. A callout loses the
  tail of its speech box, and an empty state loses the frame of its drawing. The flag is set when he
  mounts, not when his first drawing has loaded, so the page shifts only once.
- On a route change he walks from where he is to his seat. The stage no longer decides about "away" at
  that moment: Next may not have reset the scroll yet, and a seat that only seemed out of view sent him
  to the dock and then back in one jump. The walk reads its goal on every frame, and the view check after
  it decides. After a lead he still stands behind the headline of the new page, so his line points at
  something.
- A walk to the spot he stands at does nothing. A walk to the spot he walks to already returns the
  running walk's promise. A second click on a lead to the same box does nothing.
- While he stands at an element he stays on it: in document coordinates he scrolls with the page without
  script, and one frame loop follows the element after a scroll (in capture phase, so a scroll inside a
  box counts too), a resize or a layout change, and stops after six frames without a change.

## Consequences

- He is always reachable at the same spot, and every trip starts and ends there.
- A page needs no attribute for him any more. `perch` on `Mascot` now only names the mood of the page.
- `walkTo` after a drag mid-walk: the interrupted walk's promise resolves. A caller that spotlights after
  it should check where he is.

## Alternatives rejected

- The seat sticking to the top like `position: sticky`: he would stay next to where the logo was, not in
  the corner the product owner chose.
- Keeping the dock for pages without a bar: the layouts of `(home)` and `[repo]` and the not-found page
  all render the bar, the login page has no companion, and the corner seat covers any page without a seat.
- A seat inside the row of tabs on a phone: that row scrolls sideways, and the start page has none.
