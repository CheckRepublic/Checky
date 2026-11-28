# 0092. Mascot as a swappable SVG set

## Status
Accepted

## Date
2026-11-28

## Context
Checky, the mascot, points at the most important note of a view. The team has not chosen a figure yet and wants to compare proposals. The figure needs four moods: calm, attentive, alarmed, happy. It must work on light and dark surfaces and offline.

## Decision
Each proposal is a set of four hand-written SVG files in `dashboard/public/checky/<variant>/<mood>.svg` with the view box `0 0 120 120`. Three variants exist: `a` tick box, `b` owl, `c` magnifier. All share one outline weight and one palette and carry their own fills, so they do not depend on the page colours.

The component `Mascot` draws a file as an image. `MascotCallout` puts a speech bubble next to it whose sentence links to a note. The default variant is the constant `DEFAULT_MASCOT_VARIANT` in `src/lib/mascot.ts`. The page `/checky` shows all twelve drawings on a light and a dark ground. Motion is a small CSS animation per mood and is switched off for `prefers-reduced-motion`.

## Consequences
- Choosing or replacing the figure is a change of one constant or of four files. No component changes.
- An image cannot take colours from the page. A drawing must look right on both themes by itself.
- The favicon `src/app/icon.svg` is a copy of variant `a`, calm. It must be replaced by hand when the default changes.
- The rule that maps the notes of a view to a mood is not part of this decision. Each view passes the mood.

## Alternatives rejected
- Inline SVG as React components: allows theme colours, but every new drawing needs code.
- A sprite sheet or raster images: harder to edit and blurry at large sizes.
- One figure only: the team asked for a choice.
