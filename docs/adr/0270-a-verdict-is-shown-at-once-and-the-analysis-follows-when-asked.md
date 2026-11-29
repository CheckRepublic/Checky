# 0270. A verdict is shown at once, and the analysis follows when asked or with the next run

## Status
Accepted. Refines 0234.

## Date
2026-11-28

## Context
Every verdict on a derived decision ran the thinkers behind the decisions at once: rule checks, drift verdicts, judgments, topics. That takes minutes and calls models, with the models and from the budget of the page that started it, with no limit per day. A reviewer who goes through twenty drafts paid and waited twenty times, for results that only the last verdict needed.

## Decision
- A verdict records the line in the review log and makes the board and the export show the decision. That step calls no model. Nothing more runs.
- The rest of the analysis follows in one of two ways: someone starts it (`checky apply-reviews <repo>`, the button "Apply now" on the decisions page, admins only, or a `checky run`), or the watcher does it with the next commit. While verdicts wait and the snapshots are the ones of the last run, a round of `checky watch` leaves out the thinkers behind the decisions. A new commit moves the head, and then everything runs.
- The board remembers how far the analysis has followed: the meta value `reviews_followed` is the last line of the review log that a run of every thinker behind the reviews has covered. The runner sets it after a run in which all of these thinkers took part and none stopped early. A verdict, a question and a run of a part of the thinkers do not set it.
- The export states what waits: `reviews` in `manifest.json` holds `pending`, the number of decisions with a verdict after that line, and `since`, the time of the oldest one. The decisions page shows a warning with that number.
- `CHECKY_REVIEW_APPLY`, or the limit `review_apply` of a repo, sets when the rest follows: `later` (the default, as above) or `now` (every verdict runs it at once, as before).
- What follows a verdict can count against a usage log and a budget per day of its own: `CHECKY_REVIEW_USAGE_LOG`, `CHECKY_REVIEW_BUDGET_ANTHROPIC_PER_DAY_USD` and `CHECKY_REVIEW_BUDGET_TYPESAFE_PER_DAY_USD` replace the general variables for `checky review` and `checky apply-reviews`. The image sets the log to `/data/review-usage.jsonl` and the budgets to 5 USD and 1 USD per day.

- Only the first step of a verdict forbids `adr.retro` to ask: it applies the verdict without a model, so the page answers at once. The follow-up (mode `now`, "Apply now", `checky apply-reviews`) lets `adr.retro` ask the occasions that are open. That calls models and costs money within the budget of the reviews, and new drafts can show new problems. Before, the follow-up asked nothing too, and `adr.retro` stayed partial with "adr_ask is off" until the next regular run. "Apply now" asks first and says that it can cost money.

## Consequences
- Going through many drafts costs nothing and each verdict answers in seconds.
- Between a verdict and the follow-up the page shows the decision as reviewed, while a rule behind a newly confirmed decision is not checked yet and drift against it still counts as a signal only. The warning says so.
- On the server the watcher follows when the repository gets a new commit. Without a new commit a verdict waits until someone presses the button.
- While verdicts wait, a watcher round without a new commit holds back every thinker behind the decisions, also for another new input, such as a pull request text that was fetched since.
- The line counts lines of an append-only log, not time, because times on the board have whole seconds and a verdict and a run can share one.

## Alternatives rejected
- Other models for the follow-up of a verdict: the model is part of the input of a thinker, so the judgments would be asked again with one model after a verdict and again with the other by the watcher.
- Run only the thinkers that call no model after a verdict: the page would then show new rule violations next to judgments and topics of the old state.
- Compare the time of a verdict with the time of a run: whole seconds make that wrong when both fall into the same second.
