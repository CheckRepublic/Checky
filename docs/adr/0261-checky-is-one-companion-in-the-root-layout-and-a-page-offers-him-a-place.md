# 0261. Checky is one companion in the root layout, and a page offers him a place

## Status

Accepted. Extends 0092 and 0225.

## Date

2026-11-28

## Context

Checky was a picture. `MascotCallout`, `EmptyState` and the hero of the start page each drew their own
(0092, 0225), so every page started him anew. He is now the main figure of the product: he greets, walks
to the thing he talks about, and is still the same Checky on the next page.

One root layout wraps every page (`dashboard/src/app/layout.tsx`). Next.js does not render a layout again
on a navigation between its pages, so a client component there keeps its state.

## Decision

- `Companion` (`src/components/checky/Companion.tsx`) is one client component. It mounts once in the root
  layout and draws Checky in an overlay at the end of `<body>`. The overlay takes no pointer events; Checky
  and his full bubble do.
- A page offers him a place with `data-checky-perch` and names the mood of that place with
  `data-checky-mood`. `Mascot` has a prop `perch` that sets both. A place can also be an element without an
  image. Checky takes the size of the place.
- His home on a page is the first visible place in document order. On the Ask page with an answer, a place
  inside the answer wins. Without a place his home is the dock, at the bottom right of the window.
- After a lead (0262) to a page without a place he stands behind the headline of the page, when that spot
  is free. So the line he says on arrival points at something.
- While the companion runs, `<html>` carries `data-checky="on"` and the image inside a place is hidden with
  `visibility: hidden`, so its box keeps its size. A place that is not his home carries `data-checky-extra`
  and shows its image again. Without JavaScript nothing is hidden, and the page works as before.
- At a place he is `position: absolute` in document coordinates, so he scrolls with the page without
  script. While he walks and in the dock he is `position: fixed`. A walk reads the box of its target again
  on every frame.
- He reads his place again on resize, on a layout change and after every route change. When the place is
  gone or hidden he goes to the dock.
- When his home is scrolled out of view and he is idle, he comes to the dock, and he goes back when the
  home is in view again. So he is always reachable.
- He moves only with a cause: the user acts, a page arrives, an answer arrives.
- The walk is one `requestAnimationFrame` loop that moves his element. The drawings animate themselves
  (0225), so a change of mood is a change of file. The new file is shown only when it has loaded.

## Consequences

- A page gets Checky with one attribute, or with `perch` on its `Mascot`. A page without a place shows him
  in the dock.
- A page with several places shows the companion at one of them and the static image at the others.
- At phone widths and with `prefers-reduced-motion` he does not walk. He is in his place at once.
- A full reload starts him anew. Remembering his place across reloads waits until after the deadline.

## Alternatives rejected

- A Checky per page, as before: his state and a walk would end at every navigation.
- Free roaming and climbing: a prototype showed both variants, and the team chose movement with a cause.
- An animation library: the drawings animate themselves, and the walk is one `requestAnimationFrame` loop.
