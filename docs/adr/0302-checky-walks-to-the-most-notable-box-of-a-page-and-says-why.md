# 0302. Checky walks to the most notable box of a page and says why

## Status

Accepted. Extends 0263, 0283 and 0287. Refined on 2026-11-28: unasked he only shows a "!", a click shows the box.

## Date

2026-11-28

## Context

Checky only spoke on a page when asked, when he led there, or with a mood lead on the briefing. He
should react to what a page shows: a measure that got worse, a red verdict, a new rule break. A model
would make him wait and costs money; the pages already know the tone of their marks.

## Decision

- Marks state their tone in `data-checky-tone`: `worse`, `alert`, `better`, `same` or `new`. `ToneBadge`
  sets it from its urgency (red is `alert`, green `better`, muted `same`, yellow none); a caller that
  knows more passes its own (`DirectionMark` says `worse`). The ledger pills say `worse`, `better`, `same`.
  A key figure says `new` on its count of new rule breaks above zero, and `alert` on its usual value (or
  its hint) when the figure is marked to watch. A red badge without a tone reads as `alert`, a yellow one
  as a weaker `warning`.
- `src/lib/checkyNotice.ts`: `seeBox` reads the visible marks of a box and the lines of the row around
  each (table row, list item, figure); `pickNotable` (pure) takes the heaviest mark (worse 5, alert and
  new 4, warning 2, better and same 0), the box higher on the page on a tie. A mark that counts zero, a
  bare red number and "new" at zero weigh nothing. Nothing weighs: no box, he says nothing.
- The sentence is built from the row's own words, without a model and without a mark under it (it can
  quote a verdict of the decision model): 'Heads up: "Modules inside a cycle" got worse, 0% to 14%.'
  The leads are `NOTICE_LEADS` of `checkyLines.ts`, one per tone. At most 200 characters, no em dash.
- `useCheckyNotice`: once per page path per tab session (sessionStorage, with an in-memory fallback),
  after he arrived and 1.2 s more (3.5 s after a lead, so his arrival line is read to its end first),
  unless it is the greeting page, or a tour, a walk, a drag, his
  bubble, his board or a question has him. Input during the wait (a press, a key, the wheel) calls it
  off. He scrolls the box into view when its top is not, walks to its top right corner, puts it in the
  spotlight and says the line for 6 s. Then the ring goes and he walks home, unless the pointer is on him.
  (Refined below: he walks there and waits with a "!", without the spotlight, the line or a scroll.)
- A click on him while he stands there runs the drop flow (0283): "Questions about this?" with the box
  as the About chip. The box's `data-checky-say` is set for that one call, so the chat repeats his line.

## Consequences

- A page gets a reaction by marking its tones; no page lists what is notable.
- The page is remembered only once he spoke, so an interrupted look comes back on the next visit.
- The drift page leads to its red verdict, the briefing to its first worse ledger row. Pages without a
  worse, red or new mark (findings, topics) keep him quiet.

## Refined

2026-11-28. The product owner: the notice is too pushy. He should fly to the box and show a "!" next
to him, to say he wants to say something; a click on him brings the yellow frame and the bubble. The
spotlight at once takes the attention away unasked. That is fine for a question and the tour, not for
something he does by himself.

- Unasked he is quiet. He walks to the box (after the same wait as before, and once a line of his own in
  his small bubble is read, such as the mood lead of the briefing, at most 3.5 s more) and stands in its
  corner with a "!" next to his head: a round badge in the yellow of the app (`--cta`) that bobs gently, still with
  reduced motion. His button is then named "Checky wants to show you something". No spotlight, no line,
  no focus change, and no scroll: a box whose top is out of the window, or less than 80 px above its
  bottom edge, has him wait with the "!" where he stands (on a phone at 390 px the ledger of the briefing
  is below the fold, so he waits at the hero). The model line is still asked when he picks the box.
- His looks and sways go on; he does not stroll at a box. The user scrolls the box away: he glides to the
  corner seat with the "!", and back with it.
- A click on him, or Enter or Space on his button, while the "!" shows: the "!" goes, the spotlight lights
  the box at once, and the drop flow opens his bubble with the sentence, the model line, "Questions about
  this?", the chips and the About chip. A box out of the window is scrolled into view first and he walks
  there; the bubble opens when the page stands. A noticed box skips the 1 s look of a drop, so a line that
  came already shows at once; else his "checking" line shows until the line comes or 6 s pass.
- The "!" goes without a click on a route change, a drag, a press, a question, his bubble or board
  opening, the tour or "Show me", and after 45 s; then he walks home, not while the pointer is on him.
- The page is remembered when the "!" shows. A dismissed or expired "!" does not come back on that page
  in this tab session; a walk taken over on the way still comes back on the next visit.
- Questions, the tour, "Show me" and a drop on a box keep their spotlight and bubble at once: the user
  asked for those.

## Alternatives rejected

- A model picks the box and words the line: slow, paid, and the line would need a model mark.
- Colour classes as the signal (`text-destructive`): they style, and change with a redesign.
- A filler line when nothing is notable: it would teach the user to ignore him.
- The spotlight and the line at once when he noticed something (the first version): it pulls the
  attention away from what the user reads, unasked. Replaced by the "!" on 2026-11-28.
