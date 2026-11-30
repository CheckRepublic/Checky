# Plan: Checky, the companion of the dashboard

Status: ready for Pat's go, 2026-11-28 18:00 CET. No approval to build yet (Pat said so three times, last 17:50), no code. State and open points: `MASTER_NOTES.md` in this folder. Base when written: `origin/main` 1e4a0db; main is at de00e2a now and a build starts from the newest main.
Deadline: Devpost Sunday 2026-11-29 10:00 CET, then a short demo.
Prototype of the behaviour: `prototype.html` in this folder. Model test: `model-latency/`.

Parts marked **(proposal)** are new in this version and not yet decided by Pat.

## 1. What Checky is

Checky is the main figure of the product. He has read every change of the repository. He greets you,
tells you the one thing that matters, takes you to the proof, and answers what you ask.

Three goals, each with a test we can run before the demo:

| Goal | Means | Test |
|---|---|---|
| Cute | He has a character: a voice, body language, small reactions. People smile and want to touch him. | A person who has not seen him clicks or drags him within the first 30 seconds without being told. |
| Pitchable | One sentence says what he is. One 45-second path shows it with real data and no dead air. | The path runs three times in a row without a failure, once with the network off after page load (saved answers only). |
| Very useful | He is the shortest way from "what matters?" to the code line, and he answers questions in about 7 s. | Clicks from opening Artemis to the code lines of the top finding, counted with and without Checky. The number goes into the pitch only after it is counted. |

## 2. Decisions taken with Pat

- Checky is the main figure. The demo must also convince by feeling: the jury is human.
- One Checky on every page. He moves only with a cause: the user acts, or an answer arrives. No free
  roaming, no climbing (variant A of the prototype).
- A click on Checky talks to him. "Ask Checky" replaces the Ask page as the entry; one still asks, but
  one asks Checky.
- He presses navigation items for the user and takes them there.
- He can be dragged with the mouse.
- A live question is part of the demo. Answers run on Opus at low effort.
- Voice waits until after the deadline.
- The tour "Show me around" and the one line per page are in (Pat, 2026-11-28 17:15).
- All product text and all text about Checky's character is English.

## 3. Facts that shape the plan (read in code, export and logs)

- One root layout wraps every page (`dashboard/src/app/layout.tsx`). That a client component there keeps
  its state across client navigation is from the Next.js docs and not yet run here; step 0 checks it.
- The mascot is an `<img>` of a self-animating SVG. A change of state is a change of file. Eleven drawings
  exist: calm, attentive, alarmed, happy, thinking, confused, sleepy, oops, walk, shy, waving. The page
  cannot pause a drawing, but each has a still copy.
- The login page already walks Checky with `requestAnimationFrame` (`lib/loginPage.ts`) and gives him a
  voice: "Psst. Password?", "I'm not looking!", "Nope, not that one.", "Too many tries. Nap time."
- `askQuestion` (`app/[repo]/ask/actions.ts`) does all a question needs: role check, limits, the command,
  and on success a redirect to `/<repo>/ask?answer=<id>`. The companion can call it unchanged.
- An answer is a view, not chat text. 10 of the 12 stored answers hold a `MascotCallout` block with the
  one sentence Checky would say. The note behind it is of five different kinds, so the answer view is the
  one destination that always fits.
- `MascotCallout` and `EmptyState` each draw their own Checky today.
- Measured on Artemis with Opus at low effort: 6.8 s from send to answer for one question, of which the
  model takes 3.8 s; 0.05 USD per answer; 7 of 7 answers valid at the first try. One question per row,
  so the time is one sample.
- A changed model or effort changes the key of every answer: the first question after the switch rebuilds
  all stored answers of that repo (measured: 30 s on Artemis).

## 4. Character: what makes him cute

### Who he is

The one on the team who actually read all of it, and can't wait to show you. Small, quick, a little
proud. Straight about what he hasn't looked at. Never preachy, and never funny about a real problem.

(Pat rejected the first wording, "eager colleague", on 2026-11-28: right idea, wrong words. He accepted
this wording the same day.)

### Voice

Two kinds of lines, never mixed in one sentence:

- **Fact lines** carry a number or a link, come from the board, and wear the mark "from the board, no
  model" or "a model chose the blocks". They follow the wording rules of the home page.
- **Character lines** are a few words in first person and state no fact about the code. They continue
  the tone of the login page.

Character lines. Pat approved the tone on 2026-11-28 and asked for more variants. Checky picks one of
the variants at random and never the same one twice in a row.

| Moment | Variants |
|---|---|
| First visit, morning | "Good morning. I read everything." · "Morning! I was up all night reading." · "You're up. I've got one thing for you." |
| First visit, later in the day | "Hi again." · "Back so soon?" · "Hey. Nothing got past me." |
| First visit, late | "Still here? Me too." · "Late one. I'll keep it short." |
| Pointer hovers him | "Hm?" · "Yes?" |
| Bubble opens | "Ask me about Artemis." · "Go on, ask." · "What do you want to know?" · "I'm listening." |
| A question runs | "Reading the board…" · "Give me a second…" · "Looking it up…" · "On it…" |
| Still running after 12 s | "Still reading. It's a big repo." · "Almost there…" |
| A second question while one runs | "One at a time." · "Still on the last one." |
| He leads | "Come along." · "This way." · "Follow me." · "I'll show you." |
| He presses an item | "Boop." · (silent) |
| He arrives and points | "Here." · "This one." · "Right here." · "Look." |
| He does not know the word | "Hm? I don't have that." · "Not sure what you mean." |
| A question fails | "That did not work." · "Hm. That didn't land." · "No luck. Try again?" |
| No right to ask | "This login can read, not ask." · "Read-only here. I can still show you around." |
| Picked up | "Whee." · "Whoa!" · "Up we go." · "Careful!" |
| Put down | "Fine here." · "Good spot." · "Comfy." · "I'll watch from here." |
| Petted (double click) | "Hehe." · "That tickles." · "Okay, okay." · "Again?" |
| Wakes up | "I'm up." · "I wasn't sleeping." · "Just resting my eyes." · "Huh? Yes. Here." |
| Start page, no repo | "Pick a project. I know all three." · "Three repos. I read them all. Which one?" · "Where to?" |
| Tour starts | "Let me show you around." · "Four stops. Stay close." |
| Tour, next stop | "Next stop." · "One more." |
| Tour ends | "That's the lot. Ask me anything." · "Tour's over. You know your way now." |
| Missing page | "Hm? Nothing here." · "Wrong turn." |
| Empty page | "Nothing here yet." · "No data. I'll nap." |

Lead-ins by mood. The mood is computed from the board, so these few words may hint at it; the fact line
follows at once:

| Mood | Variants |
|---|---|
| calm | "All quiet." · "Nothing for you today." |
| attentive | "One thing." · "Have a look at this." |
| alarmed | "Uh-oh." · "You should see this." |
| happy | "You'll like this." · "Good one today." |

### Body language

| Moment | What he does | Needs |
|---|---|---|
| Arrives on a page | walks from where he was to his place | walk drawing, exists |
| First visit | waves for one cycle (2.4 s), then calm | exists |
| Idle 90 s with no input | falls asleep; wakes when the pointer comes near or on any key | sleepy drawing, exists |
| Pointer hovers him | looks up: attentive for a moment | exists |
| Leads to a box | walks, small hop onto the box, points | exists |
| Presses a navigation item or tab | hops on it once, the item flashes in the brand yellow | CSS only |
| Question runs | thinking, hand on chin, dots | exists |
| Good page (mood happy) | one jump with stars on arrival, then calm | exists |
| Bad page (mood alarmed) | one fright on arrival, then attentive | exists |
| Empty page / missing page / failure | sleepy / confused / oops, taken from the place on the page | exists |
| Dragged | wiggles while held, squashes a little on landing | CSS only |
| Petted | happy for one cycle | exists |

A looping drawing plays once and then switches to its still copy, so he never fidgets next to numbers.
No new drawing is needed before the deadline. A "held" pose (arms up, legs dangling) is the first new
drawing afterwards.

### Rules of presence

- He moves only with a cause. He speaks unasked at most once per page.
- He never covers the thing he points at; the bubble opens toward the free side and closes on Escape and
  on a click outside.
- Phone widths and `prefers-reduced-motion`: no walking; he is in his place at once.
- He is a button for the keyboard: Enter opens the bubble, replies are announced to screen readers.

## 5. Usefulness: the jobs he does

| Who | Job | How | Model |
|---|---|---|---|
| CTO | "What needs me today?" | the sentence of the home page next to his place | no |
| CTO | "Show me." | he leads from the sentence to the box, the finding, then presses Graph and Code | no |
| CTO | "What did you not check?" | "Compared / Not covered" of the home page stays visible at his place | no |
| Everyone | Find a view | a typed view name ("drift", "map", "decisions"…) presses that navigation item | no |
| Everyone | Ask anything | field in his bubble; about 7 s; he ends at the answer view | yes, Opus low |
| Everyone | Re-ask the saved questions | chips in the bubble open the stored answer at once | no |
| Everyone | "What is this page?" | on each of the nine views his bubble opens with one fixed line about the page | no |
| Everyone | "Show me around." | a tour of four stops (Map, Findings, Drift, Decisions): he presses each item, says one sentence with a count from the export, "Next" in the bubble | no |
| Everyone | Start page | he greets and offers one chip per repository | no |

Every reply shows how he knows: "from the board, no model" or "a model chose the blocks, facts from the
board". This is his answer to "not an AI wrapper".

Not before the deadline: a question scoped to the page one is on (the command has `--scope`, the
dashboard does not pass it yet), and a note when a new run arrives.

## 6. How it is built

### One Checky, with a place on each page

- `Companion` (client component) mounts once in the root layout and draws Checky in an overlay
  (`position: absolute` in document coordinates; the wrapper takes no clicks).
- A page offers a place with `data-checky-perch`, and its mood with `data-checky-mood`. `MascotCallout`,
  `EmptyState` and the hero of the start page carry both. With the companion active the static image in a
  place is hidden, so there is one Checky. Without JavaScript the page looks as today.
- On arrival he goes to the first place of the page; without one, to a dock at the bottom right.
- The drawings are preloaded and stacked, so a change of mood shows no empty frame.

### Leading: walk, press, arrive

- `press(element)`: walk to it, show it pressed for 0.4 s, then call its real `click()`. The link or tab
  does what it always does; no routing logic is copied.
- A link or button with `data-checky-go` is led by Checky when the user clicks it. Without the companion
  it stays a normal link.
- After a route change he walks from where he was to the place of the new page.

### Talking

- One small read-only route, `GET /api/<repo>/checky?persona=`, gives the bubble its chips: the first
  `fix_first` of the briefing, the saved questions with the ids of their answers, and the counts for the
  tour.
- Typed text: a view name presses the navigation; anything else goes to `askQuestion`. While it runs he
  thinks and counts seconds, and the user can keep reading. On success the action redirects to the answer
  view and he arrives at the callout of the answer. On failure he shows the message.
- The yellow field in the top bar becomes "Ask Checky" and opens the bubble. The Ask page stays as the
  place of the full answer and of the earlier questions.

### Drag

- Desktop: 6 px threshold between click and drag; the drop snaps to the nearest place, box corner or the
  dock; the place holds until the next page.

### Model

- `deploy/models.yaml`: `answer.agent` stays `claude-opus-5-5`, effort `xhigh` becomes `low`. The local
  `config/models.yaml` stays on Haiku.
- The stored answers must be rebuilt once with the new setting. Best: the change is on main before the
  last full run of the home thread (not before 23:00), which then rebuilds them. Otherwise: one question
  per repo as admin after the deploy (about 14 answers, about 0.75 USD). How the server gets its boards
  after that run is not read yet; check it before relying on the first way.

## 7. Contract with the role home (thread "Rollenbasierte Projektübersicht im Home")

Read from that thread's plan (`../2026-11-28-role-home/PLAN.md`, 17:25) and agreed by message. That thread
is building since 17:31. Its page writes sentence, mood, "Compared / Not covered" and the action; a model
writes the sentence on top of measured facts. The companion only moves.

1. Checky's place is the hero of the home, an element of its own with `data-checky-perch`. Other pages use
   `MascotCallout` or `EmptyState`. The first place of a page wins.
2. The mood of the page: `data-checky-mood="calm|attentive|alarmed|happy"` on the same element.
3. A box he may point at: `data-checky-target="<name>"`. Names on the home, confirmed by that thread at
   17:45: fixed elements `verdict` (the hero), `figures`, `raise`, `trend`, `usual`, `map` (Engineer only);
   tiles by candidate type `rule-break`, `structure`, `large-change`, `ai-marker`, `bug-reports`, `review`,
   `decision`, `findings`, `endpoints`, `hotspot-change`. At most three tiles at a time, and each can be
   missing. Then Checky stays in his place. Tiles keep about 70 px at the top right free of click targets.
4. A button that makes him lead: a normal link or button plus `data-checky-go`. Confirmed: the hero button
   carries `data-checky-go="<target of the first tile>"` when a tile exists; links to other pages carry
   `data-checky-go` without a value.
5. Optional: `data-checky-say="..."` on a target is the one sentence he says there.
6. The briefing page has no question field of its own.
7. Roles are exactly `cto` and `engineer` (confirmed). `parsePersona` stays the only entry and returns
   only these two. "Operator" is a disabled menu entry, not an id.
8. Decision records: the home takes 0250 to 0259, open PRs of others use up to 0248. The companion starts
   at 0260.
9. The last full run on the three repos is not before 23:00 on 2026-11-28; that thread writes before it
   starts. The change of `answer.agent` should be on main by then.

### Who touches which file

| File | Companion | Role home (from its plan) |
|---|---|---|
| `components/checky/*`, `lib/checkyGuide.ts`, `lib/checkyLines.ts`, `app/api/[repo]/checky/route.ts` | new | no |
| `app/layout.tsx`, `AskPill.tsx`, `MainNav.tsx`, `TopBar.tsx`, `MascotCallout.tsx`, `EmptyState.tsx`, `(home)/page.tsx` | small change | no (confirmed 17:45) |
| `app/[repo]/page.tsx`, `components/briefing/*`, `PersonaSwitch.tsx`, `lib/board.ts` (additions) | no | yes |
| `lib/persona.ts`, `config/personas.yaml`, role menu | no (reads only) | yes |
| `src/checky/**` (thinkers, kinds, runner), repo configs | no | yes |
| `deploy/models.yaml`, `config/models.yaml` | one line (`answer.agent` effort) | one line (model of `briefing.today`) |
| `globals.css` | no: the companion keeps its styles in its own file | additions at the end only |
| `docs/adr/` | two records, from 0260 | 0250 to 0259 |

### What can start before the home lands

Everything except the last check. Steps 0 to 6 and 9 need only pages that exist today (the present
briefing uses `MascotCallout`, the finding page has the Graph and Code tabs, the Ask action exists).
Only "Checky on the new home" waits for that thread's page: its hero as his place, its tiles as targets.

Order that follows from the other plan:
- **Step 4 (model) first.** That thread ends with a full run on the three repos. If the effort of
  `answer.agent` is merged before that run, the run rebuilds the stored answers with the new setting and
  nobody has to trigger them one by one afterwards.
- **Then steps 0 to 3** in a worktree of its own, from the newest main.
- **Last:** the check on the new home, when its branch has the page.

## 8. Pitch

### In one sentence **(proposal)**

"Checky has read every change in your repository. Ask him what matters, and he walks you to the line of
code."

### Story in four beats, each tied to a line of the CTO

| His line | Beat | What the jury sees |
|---|---|---|
| "Every morning I check my smartphone." | Checky is the morning check. | He waves and says the one sentence of today. |
| "Do we still see the code that we are shipping?" | Nobody reads everything. Checky does. | "I read 16 changes. One stands out." |
| "How do I stay in control?" | He shows the proof and says what he did not check. | He walks to Findings, presses it, then Graph, then Code. "Not covered: reviews, production." |
| "It is not an AI wrapper challenge." | Facts are measured; the model reads and writes on top of them, and a gate checks it. | The mark on each reply; then one live question, answered in about 7 s. |

### Demo path (about 45 s)

| Time | Presenter | Checky |
|---|---|---|
| 0 s | opens Artemis as CTO | waves, "Good morning. I read everything.", stands next to the sentence of the home |
| 5 s | clicks "Show me" | "Come along.", walks to Findings, hops on it, the page changes, he lands and points: "Here." |
| 15 s | clicks "Graph", then "Code" in his bubble | presses the tabs; the code lines are on screen |
| 25 s | clicks Checky, types one question | thinks, counts seconds; arrives at the answer view |
| 38 s | drags him aside, double-clicks him | "Whee." / "Hehe." |
| 45 s | "He says what he checked, and what he did not." | calm |

The fact lines in this table are examples of wording. The real ones come from the export on the day.

### Safety net

- The demo questions are asked once before the pitch, so the saved chips answer at once if the network or
  the model fails.
- Nothing on the path needs a microphone, a second browser or a rebuild.
- If a second person asks about the same repo at the same moment, the question is refused with a message.
  The presenter asks; the jury asks after the pitch.

### Hard questions

| Question | Answer |
|---|---|
| "Is this a chatbot on top of an LLM?" | No. Every number is measured without a model. A model reads, weighs and writes on top of those facts, a gate refuses any number or name that is not in them, and the page marks what was measured and what a model wrote. |
| "Which model answers?" | Opus at low effort, about 0.05 USD and 7 s per question, measured on Artemis. |
| "Is the mascot a gimmick?" | He is the navigation: the count of clicks to the code line with and without him (to be measured, section 1). |
| "What if he is in the way?" | Drag him; he keeps to his place and speaks unasked at most once per page. |

### Assets for the submission

- A screen recording of the demo path, cut to a GIF of about 15 s, at the top of the README and on Devpost.
- Two screenshots: Checky pointing at the finding, and Checky at an answer.
- A short section "Checky" in the README: what he does, the mark on replies, the measured time and cost.

## 9. Steps and cut line

| # | Step | Result | Estimate |
|---|---|---|---|
| 0 | Spike: companion in the root layout, navigate, run a slow action | proof that state and a running question survive navigation; else keep them in `sessionStorage` | 0.5 h |
| 1 | Core: overlay, places, dock, moods, walk, bubble, greeting | one Checky on every page | 1.5 h |
| 2 | Leading: `press`, `data-checky-go`, the route, chips, view names | "Show me" presses Findings and lands on the finding; Graph and Code tabs | 1 h |
| 3 | Asking: field in the bubble on `askQuestion`, thinking and failure, "Ask Checky" pill | a typed question ends at the answer with Checky at the callout | 1 h |
| 4 | Model: effort low in `deploy/models.yaml`, ADR | own small PR, can merge first | 0.5 h |
| 5 | Character pack: lines, play-once, sleep and wake, hover, press hop, happy and alarmed on arrival, pet | he feels alive | 1.5 h |
| 6 | Drag to park, with wiggle and landing | desktop | 1.5 h |
| 7 | Phone, reduced motion, keyboard; all flows tested with screenshots | evidence table | 1 h |
| 8 | Pitch assets: recording, GIF, screenshots, README section, clicks counted | ready for Devpost | 1 h |
| 9 | Tour "Show me around" and the line per page | someone new sees the main views in a minute | 1.5 h |

Estimates are mine and not measured. Total about 11 hours.

- **Must for the demo:** 0, 1, 2, 3, 4, 7, 8.
- **Makes him cute:** 5, then 6.
- **Wanted by Pat:** 9 (the tour and the line per page). The line per page is small and moves into step 2.
- **First to drop when time runs out:** 6, then the tour.

Expected change: about 750 added lines, about 40 changed.
New: `components/checky/Companion.tsx` (about 380), `lib/checkyGuide.ts` with a test (about 140),
`lib/checkyLines.ts` (about 40), `app/api/[repo]/checky/route.ts` (about 60), two ADRs (about 80), README
section (about 30).
Touched: `app/layout.tsx`, `MascotCallout.tsx`, `EmptyState.tsx`, `(home)/page.tsx`, `AskPill.tsx`,
`MainNav.tsx`, `package.json`, `deploy/models.yaml`, `docs/adr/README.md`. The styles of the companion
live in a file of their own next to the component; `globals.css` stays untouched.

## 10. Checks

- `pnpm lint`, `pnpm typecheck`, `pnpm test:auth`, the new `node --test` for `checkyGuide`, `pnpm build`.
- In the browser on the three real exports, desktop and phone width, light and dark: greeting, "Show me"
  through the navigation and the tabs, a saved question, a typed question (fake model, and once live),
  a failed question, drag, sleep and wake, missing page, empty page, login without the right to ask.
- The three tests of section 1.
- Cross-vendor code review (Sol, xhigh) before the push. No separate plan review: one UI component and
  one read-only route, no change to shared contracts.

## 11. Risks

- He stands on stale coordinates after a layout shift (tabs, folds, the 30 s refresh). He re-reads his
  place on resize and on route change and falls back to the dock when the place is gone.
- The bubble covers content. It opens toward the free side and closes on Escape and on a click outside.
- Two threads write decision records and one model file at the same time. Numbers are split (companion
  from 0260), and each changes a different line of `deploy/models.yaml`.
- Cute turns into annoying. The rules of presence in section 4 are the guard; the 30-second test in
  section 1 is run with a person who has not seen him.
- Time. The cut line in section 9 keeps the demo path safe.

## 12. After the deadline, and what is not built

Pat's rule (2026-11-28): YAGNI limits extra machinery and rare cases, not features. So features are
ordered, not dropped.

Features that come after the deadline, in this order:
1. Voice in and out (Pat agreed to wait).
2. Questions scoped to the page one is on (the command has `--scope`).
3. A note from Checky when a new run arrives.
4. A "held" drawing for dragging, then eyes that follow the pointer (needs the drawing inside the page).
5. Remembering his place across reloads, and a "sit still" switch.

Not built, as extra machinery:
- A chat history in the bubble and an answer view inside the bubble. An answer is a view on its own page.
- A new server action for questions. The existing one is used unchanged.
- Free roaming and climbing: Pat chose movement with a cause.
