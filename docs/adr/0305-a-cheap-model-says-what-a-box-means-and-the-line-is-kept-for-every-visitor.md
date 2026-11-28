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

## Alternatives rejected

- Jev: no free text.
- The server action as the only path: the browser queue (above).
- Haiku at its default effort: no better lines, slower and more variable.
