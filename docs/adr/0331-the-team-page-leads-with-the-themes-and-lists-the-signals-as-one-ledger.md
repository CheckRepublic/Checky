# 0331. The team page leads with the themes and lists the signals as one ledger

## Status

Accepted. Refines 0314.

## Date

2026-11-29

## Context

The team page (0314) showed the four themes as a panel of small text, then one panel per theme that printed the
reading and its sentence a second time above a grid of charts. Fourteen charts of equal weight filled three
screens. What the CTO has to raise with the team was the smallest text on the page, and which signals moved
could only be read chart by chart. Flow, a theme of one signal, took a whole panel for one chart.

## Decision

- The page opens with the headline at 26px over the four themes as tiles in one row, in the thinker's order. A
  tile holds the label, the reading, the flag, the sentence and, for a concern, the question for the team. Only a
  flagged tile is tinted (orange for worth a look, green for going well), so the two that ask for attention stand
  out. A tile links to the signals of its theme.
- A theme shows its flag as a face in place of the pill: a smiling one for going well, a frowning one for worth a
  look, a neutral one for a theme without a flag, and a dashed circle for a theme that reads no direction (Not
  enough data, Not measured, First reading; `themeReadable`). The face carries the word as its tooltip and for
  screen readers, a key under the tiles names the faces on screen, and the same face heads the theme's group in
  the table. Each theme also has an icon of its own beside its label.
- The signals are one table, "The signals behind the themes", grouped under the themes. A row states the signal,
  what its value rests on in words ("58 pull requests", "166 judged comments"), the value of the latest full
  quarter, the movement against the baseline (an arrow and "from 1.60") and the quarters as a small line.
  `baseLine` in `lib/harmony.ts` words the base; for a signal the dashboard does not know it says nothing.
- A movement has an arrow and one colour for every direction. A signal that moved is set in medium weight, a
  level one is quiet. Nothing in the table is green or orange except the flag of a theme, as 0314 demands.
- The small line (`components/team/QuarterSpark.tsx`) starts at zero, draws the baseline dashed, the stated
  quarter as the large dot and a partial quarter hollow, and has a tooltip per quarter. It carries the same
  summary for Checky as `QuarterChart` (0301).
- The sentence of a theme is printed once, in its tile. The numbers of every quarter stay in the fold under the
  table, the limits in their panel.
- On a phone the movement moves under the label and the small line is left out.

## Consequences

- The page is about a quarter shorter, and the headline and the four themes are on the first screen.
- A row has no axis. The exact value of a quarter is in the tooltip and in the fold.
- A line from zero is flat for a signal that changes by a few percent. The size of the step is in the two printed
  values.

## Alternatives rejected

- Keeping one chart with axes per signal: fourteen charts cannot be compared at a glance, and their 11px labels
  shrink further in a denser grid.
- Lines scaled to their own range: a level signal would look like one that moved.
- A face per signal: it would judge a single signal, which only a theme may (0314).
- Colouring the arrows by good and bad: a signal alone has no agreed good direction (0314).
- Sorting the themes with the concerns first: the briefing card shows them in the thinker's order, and the tint
  already points at them.
