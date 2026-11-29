# Design rules of the dashboard

These rules are binding for everything under `dashboard/src`. Read them before you add or change a page.
The dashboard looks like Check24, a comparison portal: sober, dense and flat. When a rule and the
code disagree, the code is wrong. When you need something the rules do not cover, extend a shared
component and add the rule here in the same change.

The tokens are in `dashboard/src/app/globals.css`. The shared pieces are in `dashboard/src/components`
(`type.ts`, `surface.ts`, `shell.ts`, `Panel`, `PageHeader`, `PageGrid`, `Tiles`, `ResultCard`, `Chip`,
`Segmented`, `DataTable`, `EmptyState`, `Fold`) and `dashboard/src/components/ui` (shadcn/ui).

## The reference: what Check24 looks like

Read from the stylesheets of check24.de, so the tokens can be compared with them:

- A navy bar (`#022d94`) with white text at the top, a white page below it. Grey is only a light tint.
- Link blue `#0563c1`, text `#181818`, secondary text `#666666`, hairline `#dcdcdc`, row hover `#f7f7f7`.
- Yellow `#f6b800` for ratings, `#ffbb1c` for the search action, red `#e30613` for the counter dot.
- Inter in the weights 400 to 700. Text is small: 12 to 14px in lists, nothing set in capitals,
  no letter spacing.
- A content column of 1280px.
- Cards are flat: white, a hairline, no shadow. The only shadow is a soft one under layers
  (`0 0 8px rgb(0 0 0 / 0.16)`).
- Small flat one-colour icons. No decoration, no animation besides a loading state.
- Short factual labels in sentence case.

## What the dashboard never does

Each of these makes a page look generated. None of them appears on Check24.

- No gradient as decoration, no glow, no glass or blur, no coloured soft shadow.
  A gradient is allowed only as a data mark: a hatching in a chart, the ramp of a legend.
- No shadow on a card and no lift, scale or shadow on hover. Hover changes a colour, nothing else.
- No violet or other colour outside the tokens. `--bonus` marks the bonus task and nothing else.
- No text in capitals, no `tracking-*`, no small label above a headline for decoration.
- No emoji, no sparkle icon for "AI", no icon in a tinted circle in front of a figure or a headline.
- No coloured stripe on the left of a card for decoration. The stripe has one meaning (see "Colour").
- No corner above 10px on a box. No pill that is not a button, a chip or a tab.
- No large centred headline with a claim. A page starts with `PageHeader` and then shows data.
  The one exception is the navy band (see "The navy band").
- No motion that only decorates. The motions in `globals.css` each say one thing and are documented there.
- No marketing words: a label names a fact the data states.

## Colour

Use the token classes only (`text-foreground`, `bg-muted`, `text-primary`, ...). No hex, rgb or
Tailwind palette colour (`slate-500`, `blue-50`, `bg-white`, `text-black`) in a component: it would
not follow the dark theme. A new colour is a new token in `globals.css`, with its dark value.

Every colour has one meaning:

| Token | Meaning |
|---|---|
| `primary` (blue) | Interactive only: a link, a button, focus, the selected item of a control. |
| `brand` (navy) | The top bar. |
| `chart-1` (navy) | Data: key figures, bars, lines, a state that is "in progress". |
| `chart-2` to `chart-5` | Further series of a chart, in this order. |
| `det`, `llm`, `dm` | Who wrote a note: measured (grey), a model (amber), the decision model (teal, dashed). |
| `success`, `warning`, `destructive` | Urgency only: good, look at it, broken. Never a category of data. |
| `counter`, `rating`, `cta` | The red count dot, the stars, the yellow frame of the question field. |
| `muted-foreground`, `faint` | Secondary text; `faint` for the least important (axis labels, credits). |

- Something that is not clickable is never blue. A spinner, a "running" label, a progress bar take `chart-1`.
- A tinted background comes with its token pair (`bg-warning-bg text-warning`). Do not build a tint
  with an opacity (`bg-primary/10`, `border-destructive/40`) where a token exists. Opacity steps of
  `chart-*` are fine for data marks.
- The stripe on the left edge (`border-l-[3px]`) marks authorship: amber for a model, teal for the
  decision model. Nothing else gets a stripe; a quiet rule in front of a quote is `border-l-2 border-border`.
  Text a model wrote is drawn by `ModelText`, which sets the stripe and its light fill; do not rebuild it.
- Hover surfaces: `row-hover` for a row of a table or a list, `surface-hover` for a card or a
  secondary button, `accent` for a menu item or a ghost button.

## Type

Inter for text, IBM Plex Mono for ids, paths, code and commands. Sizes, and nothing between them:

| Size | Class | Used for |
|---|---|---|
| 11px | `text-[11px]` | Labels inside a chart or a diagram, the counter dot, mono chips. |
| 12px | `text-xs` | Meta lines, chips, hints under a field. |
| 13px | `text-[13px]` | Dense interface text: table cells, small buttons, segmented controls, folds. |
| 14px | `text-sm` | Body text, captions, reading text. The base size. |
| 16px | `text-base` | The title of a card (`cardTitle`). |
| 18px | `text-lg` | A head above a group of cards (`sectionTitle`). |
| 24px | `text-2xl` | The title of a page (`PageHeader`). |
| 26/28px | `statValue` | A key figure. One size for every figure of every page. |

- A heading takes its class from `type.ts` (`sectionTitle`, `cardTitle`, `subTitle`, `cardCaption`),
  never sizes of its own. The same level looks the same on every page.
- No 10px, 12.5px, 15px, 17px. A lead sentence is `text-base`, reading text is `text-sm`.
- Larger type than `statValue` exists in three places only: the headline of the navy band,
  `ScoreBadge` and `RankNumeral`.
- Weights: 400 for text, 500 for controls and chips, 600 for headings and figures. 700 only for a
  rank or score numeral. Never 800 or italic for emphasis.
- Sentence case everywhere. Numbers in columns and figures get `tabular-nums`.
- Reading text is at most about 80 characters wide (`max-w-[80ch]`).

## Shape

| Radius | Class | Used for |
|---|---|---|
| full | `rounded-full` | Buttons, chips, tabs and segmented controls, dots, bars. |
| 10px | `rounded-lg` | Cards, panels, inputs, selects, alerts, popovers, menus. |
| 6px | `rounded-md` | A clickable row, a menu item, a code block, a tooltip. |
| 4px | `rounded-sm` | Inline code, small marks in a chart. |

- A form field (input, select, textarea) is `rounded-lg`, not a pill. The one exception is the
  question field of Checky with its yellow frame.
- `rounded-xl`, `rounded-2xl`, `rounded-3xl` and arbitrary radii are not used on boxes.

## Surfaces

- A card is `surface` from `surface.ts`: `rounded-lg bg-card shadow-card`. `shadow-card` is a 1px
  hairline, not a shadow. Never add `border` to a card: the outline would double.
- Padding of a card is `surfacePad` (`px-5 py-4`). A card with a title is a `Panel`; do not rebuild
  its header by hand.
- A quiet box inside a card is `surfaceInset` (a muted fill, no outline). A state box uses its token
  pair without a border (`bg-danger-bg`).
- What floats (popover, menu, sheet, the hover card of a chart) uses `shadow-overlay`, the only real
  shadow of the app. Use `overlay` from `surface.ts` for one built by hand.
- "Nothing here" has three forms and no others. A page or a whole panel without data: `EmptyState`
  (`variant="card"` on a page, `variant="plain"` inside a panel). A block of a page that misses its
  data: `surfaceInset` with `text-[13px] text-muted-foreground` (`BlockEmpty` in `views/blocks.tsx`).
  One line inside a card: `text-sm text-muted-foreground`. A table says it in its `empty` text.
  No dashed boxes built by hand.

## Layout and spacing

- The page box is `shellContainer`: a 1280px column with 16/24px gutters. A page root is `PageGrid`
  (twelve columns) or `PageStack`; both set the gap between cards (16px, 20px from `lg`).
- Inside a card: 20px to the sides, 12px between blocks (`gap-3`), 8px between related items (`gap-2`).
- Pages are dense: a table row is about 36px, a control 28 to 36px. No section padding above 24px.

## Controls

- A button is `Button` from `ui/button`. Do not style a raw `<button>` or `<a>` as a button; a link
  that looks like a button is `<Button asChild>`.
  - `default` (filled blue): the one primary action of a view.
  - `outline` (blue outline): the same action repeated in a list, or the second action.
  - `secondary` (grey outline): neutral actions, filters, toggles.
  - `ghost`: quiet actions in a toolbar. `link`: an action inside text. `destructive`: deletes something.
  - Sizes: `sm` (32px) is the default inside cards and toolbars, `default` (36px) next to an input,
    `xs` (28px) inside a dense row, `lg` (40px) only for the main action of a form.
  - Do not override height, radius or weight of a `Button` with classes. Two exceptions: a button
    whose label is a whole question may wrap (`h-auto min-h-8`), and the send button fills the
    height of the question field.
- One of several options: `Segmented` when the choice lives in the URL, `Tabs`/`HashTabs` for sections
  of a page. The selected item is a light blue pill (`bg-secondary text-primary`). A toggle that is
  on looks the same; it is never a filled blue button.
- A small label is `Chip` (or `Badge`): 22px, 12px text. Do not build a pill by hand. The label at
  the top of a result card is `LabelChip`.
- A table is `DataTable`. It sets the edge, the header and the row height.
- A fold is `Fold`; an explanation behind an icon is `InfoTip`.
- Icons are lucide, in the default stroke: `size-4` in a button, `size-3.5` in a small control,
  `size-3` in a chip. Arrows in text are the glyphs "→", "↑", "↓".
- Focus is the blue ring the components bring. Do not remove or restyle it; on the navy bar use `brandFocus`.

## Charts

- Series take `chart-1` to `chart-5` in order; a single series is `chart-1`.
- Axis and tick labels: 11px, `muted-foreground`. Grid lines: `border`, 1px.
- A line of data is 2px, a sparkline 1.5px. A reference line is dashed `3 3`, a period that is not
  complete is dashed `3 2`.
- A bar track is `h-2 rounded-full bg-muted` (`h-1` inside a dense row). The mark of a legend is `size-2.5`.
- A hover card of a chart is `overlay`. A legend is plain text with a small mark, not a row of pills.
- Urgency colours mark a threshold or a violation, not a series. A band behind a chart that marks
  a span of time is neutral (`fill-foreground/[0.06]`).

## The navy band

The start page and the briefing each open with one band in `brand` navy: a headline, one line of
text and Checky's question field. It is the header of Check24 with its search field, and the only
place where a headline is larger than a page title.

- Both bands use the same headline (26/32/38px by breakpoint, weight 400) and the same text below it.
- The question field is a white pill with a 3px `cta` frame, the same on the start page and in the
  chat. It has no shadow; focus shows as the standard ring around the frame. The send button inside
  the white field is the blue `default` button. An action that stands on the navy itself is the
  yellow button (`bg-cta text-brand`).
- Below the band the page follows every other rule: `sectionTitle`, `Panel`, `statValue`.

## Motion

- `transition-colors` at the default 150ms is the only transition of a control.
- The keyframes in `globals.css` (briefing, pipeline, bars, Checky) are the whole set. A new one
  needs a reason written next to it and must stop under `prefers-reduced-motion`.

## Words

- Short and factual, in sentence case, without an exclamation mark. Say what the data states.
- A button names what happens ("Open finding", "Create issue"), not "Click here" or "Learn more".
- An empty state says what is missing and how to get it.

## Checky

Checky, the mascot, is the only character of the app. His drawing and his movement are his own
(`dashboard/src/components/checky`). The chat, the desk and the bubbles around him follow these
rules: they use the tokens, the radii and the buttons above.

## The login page

The login page (`dashboard/src/lib/loginPage.ts`, ADR 0229) is outside these rules. It keeps its
dot grid, its glow, its shadows and its own sizes. Do not bring it in line.

## Before you finish a change

- `pnpm lint && pnpm typecheck` in `dashboard/`.
- `pnpm test:design` checks the rules that can be checked by a search (colours outside the tokens,
  sizes outside the scale, shadows, gradients, capitals). A real exception goes into the allowlist
  of `scripts/design.test.mjs` with its reason.
- Look at the page in both themes.
