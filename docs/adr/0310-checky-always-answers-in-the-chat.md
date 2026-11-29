# 0310. Checky always answers in the chat

## Status

Accepted. Extends 0284 (Checky's chat) and 0300 (the page context). Builds on 0305 (`checky explain`).

## Date

2026-11-28

## Context

On the night of 2026-11-28 a teammate rebuilt the Artemis board several times. While
`/data/boards/artemis.sqlite` was missing, `checky ask` exited with code 3 ("No completed analysis for
artemis at /data/boards/artemis.sqlite. Run checky run for this repository first."), and the chat showed
the red line "The question could not be answered right now (reference ...)". Earlier that night a question
timed out after 90 s while the analysis held a lock. The product owner: "It is a hackathon, we are a team of
4, this is to be expected. Whatever happens, Checky as a chatbot must not fail because of it."

## Decision

- `checky chat <repo> <question> --context <page> [--persona] [--history] --json` gives a quick answer
  without the board. Like `checky explain` it asks one model through the gateway, with its budget and its
  usage log, opens no board and takes no lock (0290). It prints `{reply, model, seconds, cost_usd}`;
  without a reply also `error`, and exit code 1. It refuses an empty question or one over 500 characters,
  and it cuts the page at 4,000 and the history to its last 2,000 characters.
- The purpose is `chat.quick`: Claude Haiku 5.5 at effort low in `config/models.yaml` and
  `deploy/models.yaml`.
- Besides the page, it reads a few lines of the export that the dashboard shows anyway:
  - the head commit,
  - the briefing headline of the role against the day before,
  - the top 5 findings of the head, each with at most 3 modules.

  A missing or half-written export gives fewer lines, never an error.
- The prompt asks for 1 to 4 short sentences from the page, the facts and the chat only. When they do not
  cover the question, Checky says what he can see and what he cannot, and he never invents numbers. He
  answers in the language of the question and uses no em dash.
- The chat (`askChecky`) falls back to the quick answer only when the command ran and gave no answer
  (`runQuestion` marks it `failed`):
  - a failed command, such as exit code 3 while the board is rebuilt,
  - the time limit,
  - a model or budget stop,
  - "no answer".

  A refusal the user should read keeps its own text: login, role, the question text, a busy repository,
  the limits. The chat gives the full answer 45 s (`CHAT_TIMEOUT_SECONDS`); the Ask page keeps 90 s.
- `src/lib/quickAnswer.ts` runs the command, resolved from `CHECKY_ASK_CMD` as for explain:
  - 4 processes at once and 24 waiting,
  - a 20 s time limit,
  - 200 replies kept, keyed by repository, role, question and a hash of page and history.

  The question has passed the limits of the chat already.
- The server logs the real failure under its reference (`[ask <ref>]`), then what the chat did
  (`[chat <ref>]`).
- When the quick answer fails too, Checky says a line of `SORRY_LINES` in `checkyLines.ts`:
  - after "No completed analysis": "My notes are being rebuilt right now. Ask me again in a few minutes,
    or look around with me meanwhile.",
  - otherwise a general honest line.

  Neither case shows the red error text.
- In the chat a quick answer is a normal Checky message with the mark "quick answer from this page, a model
  wrote it". It has no board and no "Show the board". A chip "Try the full answer" ("Ask again" under the
  sorry line) asks the same question again. On a phone the quick answer stays in the bubble.
- A quick answer does not walk him to a box it names and lights none. Only the board closing ends the
  light of a named box (0285), and a quick answer opens no board: the page stayed dimmed after Escape.
- `scripts/fake-ask.mjs` has a `chat` mode (a reply after 400 ms). A question with "rebuild" exits 3 with
  the production text. "outage" also fails the chat mode. "slow" answers after 60 s.

## Consequences

- Measured on the dev server with login on and the fake command:
  - a "rebuild" question got its quick reply in 0.5 s,
  - a "slow" one got it after 45.5 s,
  - "outage" got the rebuild line,
  - the 15 s limit of a login still showed its own red text.
- One real call on Artemis ("Which module should we refactor first, and why?", page of the briefing) took
  3.4 s model time and 3.9 s in all, and cost 0.00018 USD.
- The quick answer is model text without the board's checks. It is marked, and it names only what the
  page and the export lines say. A question that needs the board gets "I can't see that" instead of a view.
- "Try the full answer" right after a quick answer meets the limit of one question per 15 s on the public
  dashboard. The limit shows its own text, as before.

## Alternatives rejected

- Showing the red error with a reference: the product owner ruled it out for the chat.
- Waiting 90 s in the chat before the fallback: with the quick answer the user would wait over 90 s,
  close to the 100 s of Cloudflare.
- Reading the board read-only for the quick answer: the board is exactly what is missing during a rebuild.

## Refined (2026-11-29)

The product owner found Haiku's lines shallow ("Haiku is very dumb"). `chat.quick` runs on Claude Opus 5.5 at effort
low in both model files, the model of the answers. A line takes longer (about 3 to 4 s), which the prefetch and the
server cache hide for the next stops and every later visitor.
