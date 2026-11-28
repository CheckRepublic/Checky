# 0231. adr.retro writes one draft per decision, with the stated reason and a computed confidence

## Status
Accepted. Refines 0120 and 0186. Refined by 0266 (the token budget is the limit adr_budget_tokens, 400,000) and 0268 (steps and batches, an answer may be empty, a draft names its kind).

## Date
2026-11-28

## Context
`adr.retro` wrote one draft per changepoint. Two of the three drafts that Haiku wrote for `results/` summed up a period: the Artemis draft of 2026-06 held four unrelated choices, the Kafka draft was named after a quarter. The Artemis drafts were written again with Opus since, still one per changepoint. The date of a draft was the end of its window, the model saw only the first 600 characters of a pull request, and a draft said neither why the team decided nor how much it rests on.

## Decision
- One call per changepoint returns `decisions`, a list of one to three entries. One entry is one choice. Each has its own `sources`. A pack without a change allows one entry, because no change could tell two drafts apart.
- An entry has `title`, `context`, `decision`, `reason`, `alternatives`, `consequences`, `sources` and `reason_sources`. `reason` is filled only when a change, pull request or issue of the pack states it, and `reason_sources` names that note. A reason without such a source is refused. `consequences` holds what the pack shows, no forecast.
- When the pack holds changes, every entry cites at least one change. The first cited change by merge date leads the draft: `date` and `valid_from` are its merge date, and `adr_id` is "derived-" plus its change id ("derived-pr-123"). Two entries with the same first change are refused. An entry without a change keeps the hash of the changepoint as its id.
- The subject holds the modules of the changepoint that the cited changes touch.
- The pack also holds the pull request and issue notes the changes link, with title, text and labels, cut like every pack entry. At most 8 issues.
- `confidence` of the note is computed: 0.4 for a draft that passed the checks, plus 0.3 for a stated reason, plus 0.2 for two cited changes or more, plus 0.1 for a cited drift item.
- After the second answer the entries that pass are written and the others are recorded as refused.
- For a note of kind `adr` the text of the pull requests, issues and changes of its pack vouches for names (`pack_refs(..., change_text_names=True)`). This refines 0180 for decisions only: on Artemis two drafts were refused for naming `WebSocket` and `PrimeNG`, which stand in the pull request texts they were written from. Commit bodies still vouch for nothing, and topics keep the strict rule.
- The thinker has version 2.1.0, so every changepoint is asked again once.
- The token budget of the thinker is 800,000. With the pull request texts one changepoint of Artemis takes about 65,000 tokens, and the earlier 200,000 ended the run before a single change was asked about.

## Consequences
- The same number of model calls as before. The request is longer by the pull request texts, the answer by the extra entries.
- The id of a draft no longer changes when a new snapshot moves the median of the changepoints.
- A draft can be older than the end of its window. `classify.drift` counts it as in force from its merge date on.
- The kind `adr` checks `reason` and `alternatives` like the other text fields, and `reason_sources` like `sources`.
- A draft can name a class that only the author of a pull request mentioned and that the code no longer has.

## Alternatives rejected
- Group the changes of a window by shared modules first and ask once per group: more calls, and large refactorings share most modules.
- Ask the model for its confidence: a model rates its own text too high, and the number could not be checked.
- Keep the end of the window as the date: a reader looks for the decision at the wrong time.
