# 0287. Checky knows the boxes of a page and says one sentence about each from its own text

## Status

Accepted. Extends 0263 and 0283. Refined by 0305 (a model writes the line; `boxLine` stays the fallback).

## Date

2026-11-28

## Context

The walk of "Show me" (0286), a drop on a box (0283) and an answer that names a box all need Checky to
know the boxes of a page: their titles, what they show, and their order. Only the briefing marked its
boxes (`data-checky-target`). A line about a box must stay honest (0263): it is a fact line, so it may
only say what the box shows, and no model writes it.

## Decision

- A box is a titled panel or a named target. `Panel` sets `data-checky-box` and, with a text title,
  `data-checky-title`. `BOX_SELECTOR` of the stage and `src/lib/checkyBoxes.ts` use the same selector.
- `findBoxes()` gives the visible boxes inside `<main>` in reading order: rows top to bottom, each row left
  to right (16 px make a row). A box inside another box is a part of it. Checky's board lies outside
  `<main>`, so the panels of an answer on it are no boxes of the page.
- `boxTitle(box)`: `data-checky-title`, else the aria label, else the first line of the labelling element
  or of the first heading.
- `describeBox(box)` gives the title, one line, and a context of at most 600 characters of the box's text
  for the agent. The text is read per block, flex item, grid cell and drawing text, without the words of
  controls (buttons, tabs, sliders, labels, the value of a slider), without hidden parts, and with a space
  where only a margin parts two words.
- The line (`boxLine`, a pure function): 'This is "<title>": <fact>.' The fact is, within the first eight
  lines of the box, the first value with the name above it and the words after it ("Merged changes: 6,
  usual 5 a day"), or the first sentence with a number. Dates alone and numbers without words around them
  are the ticks of an axis and are skipped, and so is a link that is an action ("Open exam on the map").
  Without a number: the first sentence of the box, or the short caption under its title. The line is cut
  at 200 characters and holds no em dash.
- A box whose first lines are no good fact names its own line in `data-checky-say`: the briefing hero
  (its headline) and the module map (its counts of modules, edges and cycles, which its toolbar shows).
- `matchBox(text)` gives the box whose title the text names, by whole words, the longest title first.
  Titles shorter than five characters are left out, so "Map" does not match half of all answers.

## Consequences

- Every panel of every page is a box without more markup. A page names the one box a newcomer should see
  first with `data-checky-target`.
- What he says about a box is always words of that box. A box with an odd first line reads odd; a page
  can then set `data-checky-say`.
- The helpers are pure where they can be, so `scripts/checky.test.mjs` tests them on real box texts of
  the sample repository.

## Alternatives rejected

- A model writes the sentence: a drop would wait for it, and a fact line must come from the board.
- `innerText` as the text of a box: it glues two items of a flex row ("Bug reports2 new bug reports").
