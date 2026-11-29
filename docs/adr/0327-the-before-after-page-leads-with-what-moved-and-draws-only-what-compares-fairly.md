# 0327. The before/after page leads with what moved and draws only what compares fairly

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

The challenge asks "better or worse after AI?" and names architectural drift, emerging hotspots, AI-generated
risk, and that drift is not automatically bad. A first version of this page answered none of these by name:
the verdict ledger was a third tab at the bottom, drift and hotspots were tabs with counts only, the verdicts of
the decision model on the drift (`drift.verdict`: intended, incidental, goal unknown) were not on the page, and
the marker groups had bars but no sentence about risk.

A later version answered them, but drew many facts twice: the three period measures as headline figures and again
as bars, the size of the code as the indexed chart and again as three small charts, the count of marked changes
three times, and the risk percentages in the sentence and in the bars with the group sizes in a paragraph under
it. Artemis was about 4,200px tall at 1440px wide. Each fact now has one place in the default view; the rest is in a fold.

## Decision

- The page follows the challenge, top to bottom: the headline card, "Better or worse", "Architectural drift
  and emerging hotspots" (`#drift` above `#hotspots`, each the full width), "AI-generated risk" (`#marker`)
  with the review sections after it (`#review`, `#review-groups`), then "How the work changed" with the two
  periods (`#periods`) and the growth (`#growth`), then the limits (`#caveats`). Each of these four topics has a
  section head of its own, with more space above it than between its panels. The tabs at the bottom are gone.
- The page keeps a small type scale in the briefing's style: 12px for footnotes and captions, 13px for labels,
  14px for body text, 16px for panel titles, 18px for section heads and a panel's lead sentence, 28px for a
  figure, 11px only on chart axes. Explanations a reader does not need to read a panel sit behind its info icon;
  a caveat a claim depends on (a lower bound, an observed difference, a model's reading) stays visible as
  a dashed-rule footnote, as on the verdict ledger, one per panel at most. Folds of a panel sit in one footer
  row; the links of the drift and hotspot panels sit in the panel header, so they cost no line of their own.
- "Better or worse" is the verdict ledger when its `verdict.balance` note compares the same pair as the
  report and measured something. Without such a note (Kafka and Hadoop, whose exports hold no run of the thinker), or
  with the verdict `not_measured` (checky), a card in the ledger's frame answers "No answer." in the ledger's
  place for the answer, says that the export holds no verdict and which command
  writes it, and shows the measured better and worse counts of the drift as what the export does hold, marked
  deterministic and "a count of directions, not a verdict". When the periods are not compared it shows no
  counts and says why. The page computes no verdict of its own.
- The drift panel shows how many differences got worse, better or neither and the counts of module edges,
  changed edges, cycles and endpoints in one compact row, then the verdicts of the decision model on the classified differences of the pair
  as one bar per verdict in the chart hue, under one sentence such as "16 of the 40 classified differences were
  intended: a change in their modules says it wanted them." The verdicts carry the decision model tag. Beside
  them the three largest classified differences with a known goal, one line each, the largest of each verdict among them so
  that an intended one is not pushed out by larger incidental ones, each with its verdict (linked to the verdict
  note) and its direction. The measure, the model's confidence and the notes the verdict rests on are in the
  title of the row's name and in the linked notes. Links lead to the drift page, its module graph and the
  growth chart. Goal unknown is left out of that list: on the real exports it is mostly the growth of lines
  and files, which the growth panel draws.
- The indexed chart stays at the top of the growth panel, and the drift panel links to it, so it is on the page
  once.
- The hotspots panel draws the first five emerging hotspots as one row each: the file name with its path,
  the hotspot value at the two snapshots in words ("0.06 → 0.94") and as two thin bars without labels of their
  own on the fixed 0 to 1 scale (the earlier one lighter), the commits per year, and links to the drift item, the hotspot
  finding at the later snapshot when there is one, the module on the module map and the file on GitHub. The
  first ten are in a folded table, and a link leads to all of them on the drift page.
- The marker panel, under the section "AI-generated risk", is titled "With and without a visible AI marker" and opens with one sentence from `riskHeadline`: whether
  the marked changes touched a hotspot file and were reworked within 14 days more often, less often or about
  as often (within 2 points) as the group they are set against, with both values. A group, or a rework base,
  under 100 gives no comparison, and the sentence says so. One line under it gives the share of the changes
  since the cutoff that carry a marker and the first and latest marked change; the count is the headline's
  figure and the legend's group size, so it is not said a third time. The four measures follow as paired bars,
  four in a row on a wide screen and two below that, each bar named by a short label ("With marker", "Without")
  because the legend names both groups in full with their sizes. Only the rework measure names its bases, in its
  hint, since they differ from the group sizes. One footnote keeps "an observed difference, not its cause" and
  that the marker is a lower bound; for a group too small to compare it gives the group sizes instead. The
  sentence about the sizes and the two risk signals is behind the panel's info icon.
- The page opens with a headline card: one large figure per measure the periods are compared on (a rate as a
  percent, a share in points, a median as its two values, "about level" within the band below), each with its
  before and since values in words, and the count of changes with a visible AI marker with "a lower bound". When
  the periods are not compared, one sentence says why in the place of the figures. Under it a strip from the
  window start to its end shows the length and the changes of each period, with the cutoff and the first marked
  change named at their place on the strip, and a link to the limits. The strip has no caption and no row of
  its end months: the page header states the history from its first to its last day. The figures only describe; no wording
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
- When the indexed chart below is drawn, it is the growth panel, and the three small charts with their legend
  and data sit in a fold under it ("Each measure on its own scale"): the chart already shows the same three
  measures. When it is not drawn, the small charts are shown openly.
- One wide chart sets lines of code, files, references between modules and module edges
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
- The headline gives the three period measures as its figures, so the panel "The two periods" shows only its
  title, one line and the fold "All numbers", which holds their paired bars and then the full table. The fold
  opens by itself when the periods are not compared; it then holds only the table, with a line above it that
  says why nothing is drawn. Data marks use the one chart hue (0106), and every bar prints its label and value.
- Without a review block the review section is a short dashed box with the command that fetches the reviews. With one, the
  quarter charts stay and the thinly reviewed groups get the same bars, with their table folded.
- The limits are a native `<details>` that a link to `#caveats` opens.

## Consequences

- The logic lives in `dashboard/src/lib/cohort.ts`, pure and tested by `pnpm test:cohort`; the Checky tour reads
  the same report through its `pickReport`.
- The first Checky target of the page is the answer to "better or worse": the ledger (`ledger`) or the box
  without a verdict (`verdict`). The companion walks there first on the tour, so its line for the page ends on
  that question ("First: better or worse since then?"), and the test of the line says so. "The two periods"
  keeps its target for links that lead to it.
- Drift and hotspots read the same drift items and verdicts as the drift page (`driftItems`, `driftCounts`,
  `driftVerdicts`), so the two pages show the same counts.
- A repository where little moved gets a headline that says so.

## Alternatives rejected

- Bars of the change counts of the two periods: unequal lengths would make the longer period look busier.
- Percent changes of shares: 26% to 47% as +78% overstates a movement of 21 points.
- Lines of code as two points before and after: it hides when the growth happened.
- Repeating the headline's figures as bars in the default view, or the indexed chart's measures as small
  charts: the same number appeared twice and the page got long.
- The indexed lines in one colour each, as in common before/after pictures: colour means authorship and better or
  worse in this dashboard (0106), and direct labels tell the lines apart without it.
- An index axis cut to the data: Hadoop's +2% would climb the whole plot.
- Green and red for the direction of a difference: a difference since a date is not better or worse by itself.
- Hiding the review section behind a tab: it would hide the page's Checky target and the review charts where
  they exist.
- Drift, hotspots and the ledger as tabs at the bottom: a reader of the challenge looks for them by name and
  would not find them.
- Counting better against worse into a verdict where the export has none: a count of directions does not weigh
  the measures, and the verdict belongs to its thinker.
- The verdicts as green, amber and red segments, as on the drift page: an intended difference is not better and
  an incidental one is not worse, so the bars keep the one chart hue.
