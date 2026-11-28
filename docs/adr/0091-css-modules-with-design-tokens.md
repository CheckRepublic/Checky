# 0091. CSS Modules with design tokens

## Status
Accepted

## Date
2026-11-28

## Context
The dashboard takes its look from the concept page: slate surfaces, IBM Plex Sans and Mono, 14 px base size, light and dark theme. Colour has one meaning: blue marks a deterministic thinker, amber an LLM, grey dashed a decision model. Several people add pages at the same time, so the styling must not let two pages drift apart.

## Decision
Plain CSS with CSS Modules. `src/app/globals.css` holds the tokens of the concept page as custom properties, the dark values under `prefers-color-scheme: dark`, the base element styles and a few layout helpers (`grid`, `stack`, `row`, `mono`, `muted`, `num`). Every component has its own `*.module.css` and uses the tokens only. Pages are built from the shared components (`Panel`, `DataTable`, `Tiles`, `NoteCard`, chips) and add a module only for their own layout.

## Consequences
- No styling dependency and no build step beyond Next.js. The tokens of the concept page are reused unchanged.
- A new colour needs a new token in one file. This keeps the meaning of colour visible in review.
- Class names are scoped per file, so parallel work on different pages cannot collide.
- There are no utility classes for spacing. Layout that repeats belongs in a component.

## Alternatives rejected
- Tailwind CSS: fast to write, but each page would restate colours and spacing in class lists, and the tokens would have to be mapped into a second configuration.
- A component library: brings its own look and would fight the concept tokens.
- CSS-in-JS: needs client components for styling and adds runtime cost.
