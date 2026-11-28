# 0286. The tour visits every tab and lights one box, and "Show me" walks the boxes of the briefing

## Status

Accepted. Extends 0262, 0283 and 0289.

## Date

2026-11-28

## Context

The tour "Show me around" went to four views (Map, Findings, Drift, Decisions) and said one line each. On
arrival Checky walked back to the dock, so he pointed at nothing. "Show me" in the briefing hero led to the
first tile only. Pat saw three faults: a second click on "Show me" started the walk again (he jittered and
said it all again), the tour pressed a tab and then showed no box, and a drag ended the tour. The product
owner decided (2026-11-28, 20:45) that the tour goes through all eight tabs in the order of the tab bar,
and that "Show me" walks through all boxes of the briefing, both with Next and Back.

## Decision

- One machine for both (`useCheckyTour.ts`): a list of stops, kept outside React so it survives the page
  changes it makes. A stop is a tab he presses, or a box of the page he is on.
- The tour: the stops are the navigation items of the page (`[data-checky-nav]`) in their order, as far as
  they are in `TOUR_ORDER` (`src/lib/checkyGuide.ts`: Briefing, Findings, Drift, Map, Decisions, Topics,
  Before/after, Runs and cost). A repository without data for a view has no tab, so it has no stop.
- At a stop he presses the tab (not when its page is open already), and when its page has arrived he
  walks straight to its box, not to his seat first. The box is the first `data-checky-target` of the page
  in reading order (`mainBox`, `src/lib/checkyBoxes.ts`); he waits up to one second for it, because parts
  of a page mount late. Each page marks one target: the hero of the briefing (the top of the board on the
  overview), the chart "All findings by score", "The biggest shifts", the module map, the timeline of the
  decisions, the largest topic, "The two periods", and "Model use".
- He stands in the top right corner of the box and puts it in the spotlight (0283), then his bubble says
  one line with a number. The lines are in `tourLine` (`src/lib/checkyGuide.ts`); the route
  `GET /api/<repo>/checky` counts the number the way the page counts it. Without a count he says the
  fixed line of the page (`PAGE_LINES`).
- The walk "Show me": the hero button carries `data-checky-show` instead of `data-checky-go`. A click on it
  makes one stop per box of the page (`findBoxes`), without the hero itself, which holds the button and
  was just read. The chip "Show me" of his bubble starts the same walk with the hero. At each box he says
  the sentence of `describeBox` (0287).
- The chips of a stop: "Next" ("Done" at the last stop), "Back" from the second stop on, and "Stop" before
  the last one. "Next" comes first, so the focus is on it and Enter walks the tour. "Done" brings him back
  to his seat with the question field open.
- A second click on "Show me", or a second start of the tour, while it runs keeps the stop it shows. Only a
  bubble that is closed comes back, at the same stop.
- A drag does not end the tour: the bubble stays with its stop (0283). A closed bubble (Escape, a click
  outside, a click on him) pauses it: the light goes out, and a click on him brings the stop back. That
  click is taken in the capture phase of the window, only when the tour pauses, the bubble is closed and
  the pointer did not move more than 6 px (no drag).
- A page the tour did not press ends it, as before.

## Consequences

- A new tab is a new entry in `TOUR_ORDER` and one `data-checky-target` on its page; its line is a case of
  `tourLine` and of the route.
- Without a target a page still has a stop: he takes its first box, or says the line of the page.
- While the tour pauses, a click on Checky reopens its stop, not his chat. "Stop" ends it; the field in
  the top bar opens the chat at any time.
- A line from the route carries the mark "from the board, no model". The line of a box carries none: it
  may quote model text of the box (the headline of the hero, the title of a tile).

## Alternatives rejected

- Ending the tour when its bubble closes: one Escape or one drag lost the place in the tour.
- A fixed list of eight stops in the code: a repository without a view would get a stop with no tab.
