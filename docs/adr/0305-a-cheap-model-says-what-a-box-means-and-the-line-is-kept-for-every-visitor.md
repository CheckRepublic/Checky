# 0305. A cheap model says what a box means, and the line is kept for every visitor

## Status

Accepted. Refines 0287 (a model writes the line of a box; `boxLine` stays the fallback).

## Date

2026-11-28

## Context

0287 had Checky say one sentence per box from its own text: 'This is "<title>": <first number>.' The
product owner on 2026-11-28: the hints in "Show me", on the tour and on a box only repeat what is written
there, so they are not useful. Say what a colleague would say who explains the section to someone else,
and let a cheap model write it quickly. 0287 had rejected a model because a drop would wait for it; a
line kept on the server and fetched ahead of the stop removes most of that wait.

## Decision

- `checky explain <repo> --title <t> --text <box text> [--page] [--persona] --json` asks one model under
  the purpose `box.explain` and prints `{line, model, seconds, cost_usd}`; without a line also `error`,
  exit code 1. The box text comes from the page, so the command opens no board and takes no lock (0290).
  It refuses a title over 200 and a text over 2,000 characters.
- The model is Claude Haiku 5.5 at effort low (`claude_models` and `claude_efforts` in `config/models.yaml`
  and `deploy/models.yaml`). Jev cannot write a sentence: it answers typed questions only (0058).
  Measured on 5 boxes of Artemis, model time only: effort low 1.0 to 2.6 s; Haiku's default effort 1.2
  to 5.2 s, with up to three times the cost when it thinks longer.
- The prompt asks for two short sentences: what the box tells you (at most 12 words) and why you would
  care (at most 14 words). No repeat of the numbers, at most one number, only facts of the box text, no
  em dash. The role goes in as its implicit question, not its name: with the name, lines began "For a
  CTO, ...". The command turns a dash into a comma and cuts at 300 characters.
- The dashboard runs it from `src/lib/explain.ts`. A `CHECKY_ASK_CMD` that ends in "ask" becomes the
  same program with "explain"; another one (`scripts/fake-ask.mjs`) gets "explain" as its first word.
  Every logged-in viewer gets lines, a read-only login too: it is part of the tour and costs little.
- Kept in the memory of the server: 500 lines, keyed by repository, role, title and a hash of page and
  text (the page is part of the prompt). The same box asked twice at once runs one command. New lines:
  30 per minute per login and 300 for all logins (none for admins and without login), at most 4 commands
  at once and 24 waiting. A failure is not kept.
- The browser asks `POST /api/[repo]/explain` through `src/lib/checkyExplainClient.ts`: `explainLine`,
  `prefetch` of the next three stops, a cache per tab, 12 s timeout, `THINKING_LINE` "Let me look…". The
  server action `explainBox` (`app/[repo]/ask/checkyExplain.ts`) gives the same result. The helper does
  not use it, because Next 16 runs server actions one after the other in the browser
  (`sequential-call-server`): a prefetch would wait in front of the chat and of the next stop.

## Consequences

- On the dev server with the real command: a new line 2.2 to 4.5 s (most under 3 s), a known line 8 to
  14 ms, three new lines at once 2.8 s together. A prefetched stop has its line when Checky gets there.
  The command adds about 0.35 s to the model time.
- 94 measured calls cost 0.010 USD: about 0.0001 USD per line (750 tokens in, 63 out).
- The line is model text, so where it is shown it needs the dashboard's mark for model text (0109, 0263).
  `boxLine` stays the fallback when no line comes: a limit, an error, or 12 s.
- Haiku sometimes adds a judgment the box does not state ("before release"). The prompt forbids invented
  facts; a stricter check is open.
- Later, after a review: the second sentence asked why the reader would care, and the reader's role came as
  "The reader wants to know", so the model answered that question from boxes that say nothing about it. Now
  it says what to look at in the box, or the one conclusion the box supports; every claim must follow from
  the box text; judgment words only when the box shows them as a mark; and the role comes as "The reader
  cares about", which only picks the part of the box. On six boxes of the sample briefing (CTO, live Haiku,
  0.0014 USD for old and new) the old prompt said "may break things later", "risky hotspot files" and
  "nothing alarming"; the new one stayed with the box text.

## Wired into

- The walk "Show me" and the tour "Show me around" (`useCheckyTour.ts`): at a stop he says the line at
  once when the tab has it; else "Let me look…" with his thinking drawing, and the line replaces it in the
  same bubble (`sceneLine`), so the focus stays on Next. The walk asks for the next two stops as soon as a
  stop shows. A stop of the tour is on another page, whose box is not in the page yet, so its line is asked
  when the page has arrived, before his walk to the box. The count of the route stays the first sentence.
- A drop on a box (`Companion.tsx`): "checking" for at least a second and until the line comes, then the
  line, then "Questions about this?" with the chips and the About chip.
- The notice on arrival (`useCheckyNotice.ts`): the line is asked when he picks the box, before he
  walks. He waits there with a "!" (0302, refined); a click on him puts the sentence of the mark ("Heads
  up: ... got worse, 0 to 0.02.") and the line into the chat, at once when the line came already.
- The box for the model (`components/checky/explainBox.ts`): the title, the box context of `describeBox`
  with every chart summary whole, the page view and the role of the address. It is read anew at every
  ask: after the period switch of the briefing the same box sends its new numbers and gets a new line.
- Without a line within 6 s (`WAIT_MS`), or with a failure: the line of the box (`boxLine`), without a
  word to the user. The request goes on, so the next visit has the line. A model line carries the mark
  "written by a model" (`MARK_WRITTEN`), also after a first sentence from the board. `MARK_MODEL` says that
  a model chose blocks, which is not true here.
- Measured on the dev server with the real model on the sample data: the first stop of the walk showed
  "Let me look…" and its line 1.8 s later. Next pressed the moment that line came reached stop 2 while its
  prefetch still ran (0.1 s of "Let me look…"); stop 3 and Back had their lines on arrival. The notice
  added its second sentence 1.1 s after the first.

## Alternatives rejected

- Jev: no free text.
- The server action as the only path: the browser queue (above).
- Haiku at its default effort: no better lines, slower and more variable.

## Refined (2026-11-29)

The product owner found Haiku's lines shallow ("Haiku is very dumb"). `box.explain` runs on Claude Opus 5.5 at effort
low in both model files, the model of the answers. A line takes longer (about 3 to 4 s), which the prefetch and the
server cache hide for the next stops and every later visitor.

## Changed (2026-11-29)

For a drop and a notice the answer may use the sources of the box, which the dashboard reads from the export:
docs/adr/0324. The short line of a tour stop still follows from the box text alone.
