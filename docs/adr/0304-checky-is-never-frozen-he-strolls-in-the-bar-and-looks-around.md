# 0304. Checky is never frozen: he strolls in the bar and looks around

## Status

Accepted. Refines 0289 and 0303.

## Date

2026-11-28

## Context

The product owner on 2026-11-28: Checky is far too often frozen for too long. After one cycle of 2.4 s
every drawing gave way to its still copy, and nothing moved until something happened. He should basically
never stand still: walk a bit left and right while he is in the bar, and otherwise look around. Falling
asleep is cute, but only after a long time.

## Decision

- His drawing keeps playing while he stands. Only `prefers-reduced-motion` shows the still copies, as before.
- A jump, a fright, a wave and a failure (happy, alarmed, waving, oops) play one cycle. Then he rests in a
  calmer drawing that loops: calm, attentive, calm, confused (`restingMood` in `lib/mascot.ts`). A sleepy
  place (an empty state) rests calm, so he looks asleep only when he sleeps.
- Every 3 to 7 s (random) he does one small action of his own: a look (another drawing for 2 to 3.5 s,
  sometimes to the other side) or a turn. A short motion of the body (a weight shift, a small hop or
  squash) always comes with a look or a turn, so each action lasts a moment.
- In his seat in the bar he mostly strolls: 60 to 120 px right of the seat, as far as the bar is free
  (16 px before the icon items), never left over the logo. He uses the walking drawing and faces where he
  goes, then pauses, looks, and strolls on or back. In a page place (the briefing hero), at a box and in the
  corner seat he stays on his spot.
- A stroll moves only an offset from the seat, never his anchor. Anything real ends the small actions at
  once, where he is: a walk, a press, a drag, a line or bubble, a question, the tour, the spotlight. The next
  one waits 1.5 s after it. No small action while a bubble is open.
- Phone width: looks and turns only. Reduced motion: no small actions.
- He falls asleep after 2 min (was 90 s) without pointer, key or scroll input; out in the bar he strolls
  back first. Any input wakes him with a little start (a hop and an attentive look). He speaks only when the
  pointer is near or on a key, as before.

## Consequences

- At 1440 px on `/sample/findings` he strolls up to 114 px right of his seat and stays in the first row of
  the bar, far from the icon items.
- The drawings were loops already; no SVG changed.
- The happy drawing jumps and spins, so as a look it is rare: 20 %, 40 % in a happy place.

## Alternatives

- Happy and alarmed loop forever: a jump every 3.6 s and a fright every 5 s are hectic. Rejected.
- A stroll as a walk to a new anchor: the bubble, the drop and the tour read the anchor and would see him
  leave his seat. Rejected for an offset.
