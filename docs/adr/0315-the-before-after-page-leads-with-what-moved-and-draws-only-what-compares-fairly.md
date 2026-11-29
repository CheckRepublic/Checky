# 0315. The before/after page leads with what moved and draws only what compares fairly

## Status

Accepted. Refines 0106, 0157 and 0282.

## Date

2026-11-29

## Context

The page `/<repo>/bonus` showed the `cohort.report` note (0157, 0282) as five text tiles, a table of more than 20
rows per period, a table of the marker groups and, for every real export, a large empty review panel. Nothing was
drawn, so the page did not show how the way of working moved since the cutoff, and the size of the code over time
(27 or 28 `metric.value` snapshots per repository) was not on it at all.

The export holds enough to draw it, but several of its numbers mislead when drawn: the two periods differ in length (26 and 21
months), shares invite a percent change of a percent, detector counts can sit at their cap, the marked groups can
be small, a young repository has almost no period before the cutoff, and the lines of code of Artemis stay flat
for months and then double, which a two-point slope would place at the cutoff. Green and red mean better and
worse in this dashboard, and a difference across a date is neither.

## Decision

- The page opens with a headline card: one large figure per measure the periods are compared on (a rate as a
  percent, a share in points, a median as its two values, "about level" within the band below), each with its
  before and since values in words, and the count of changes with a visible AI marker with "a lower bound". When
  the periods are not compared, one sentence says why in the place of the figures. Under it a strip from the
  window start to its end shows the length and the changes of each period, with the cutoff and the first marked
  change named at their place on the strip, and a link to the limits. The figures only describe; no wording
  says what caused a movement. The computed sentences stay as what Checky reads of the card.
- Before/after bars start at zero. Only rates, medians and shares of the periods are drawn, never their counts.
  Shares sit on a fixed 0 to 100% scale, and their difference is told in points (26% to 47% is +21 points). A
  measure within 5%, or 2 points for a share, reads "about level".
- A period with fewer than 30 changes, or an earlier snapshot without files, is not compared: the headline says
  why, and the page draws no bars, deltas or summary of the periods. The tables stay, with their change
  columns empty.
- Counts of findings stay in the table only, with "N or more" at the cap and "not analysed" as before. They are
  never drawn and never in the headline.
- Size of the code is drawn per snapshot (lines of code, files, references between modules) on a zero axis with
  the cutoff as a dashed line and changepoints as bands. Below three snapshots the two snapshots of the report
  are drawn as bars instead, which a point-in-time count allows.
- Above those small charts one wide chart sets lines of code, files, references between modules and module edges
  on one plot, each indexed to its own value at the earlier snapshot of the report's pair (= 100). The raw scales
  differ by orders of magnitude, so they can share an axis only as an index; the caption says what the lines are
  relative to. The index axis starts at zero with 100 marked, so a 3% change stays flat. Module cycles join only
  from 5 at that snapshot, since one more cycle on a base of 2 is +50% and would flatten every other line; a series
  with no value or a zero at the base is left out. The chart is not drawn below three snapshots, without a pair,
  with fewer than two usable lines, or when the periods are not compared.
- That chart stays within 0106: one hue, the line that moved most in the full colour with a
  heavier stroke, the others in a lighter tint, and every line named at its end with its change, the labels pushed
  apart so none overlaps or is cut off. On a phone the names move to a list under the plot. The cutoff is labelled
  "cutoff" with its month, never as the cause of the rise.
- The marked changes are set against the unmarked changes of the same period when the report has that group
  (`unmarked_same_period`), else against all unmarked changes, and the label says which. A group, or a rework
  base, under 100 is drawn hollow and dashed with the "small group" badge; a value that was not measured has no
  bar. All groups stay in a folded table.
- The full tables do not go away: the table of the periods is folded under the bars, and opens by itself when
  the periods are not compared. Data marks use the one chart hue (0106), and every bar prints its label and value.
- Without a review block the review section is one line with the command that fetches the reviews. With one, the
  quarter charts stay and the thinly reviewed groups get the same bars, with their table folded.
- The limits are a native `<details>` that a link to `#caveats` opens. The verdict ledger is a third tab next to
  drift and hotspots when its note compares the same pair as the report.

## Consequences

- The logic lives in `dashboard/src/lib/cohort.ts`, pure and tested by `pnpm test:cohort`; the Checky tour reads
  the same report through its `pickReport`.
- "The two periods" stays the first panel with a Checky target, with its title and description, so the companion
  and its tests are unchanged.
- A repository where little moved gets a headline that says so.

## Alternatives rejected

- Bars of the change counts of the two periods: unequal lengths would make the longer period look busier.
- Percent changes of shares: 26% to 47% as +78% overstates a movement of 21 points.
- Lines of code as two points before and after: it hides when the growth happened.
- The indexed lines in one colour each, as in common before/after pictures: colour means authorship and better or
  worse in this dashboard (0106), and direct labels tell the lines apart without it.
- An index axis cut to the data: Hadoop's +2% would climb the whole plot.
- Green and red for the direction of a difference: a difference since a date is not better or worse by itself.
- Hiding the review section behind a tab: it would hide the page's Checky target and the review charts where
  they exist.
