# 0314. Team harmony is a ledger of team-level signals, and tone comes from the decision model on a sample

## Status

Accepted. Builds on 0281, 0282 and 0313. Refined by 0329 and 0331.

## Date

2026-11-28

## Context

The CTO asks "What do I have to raise with my team?", and Checky said nothing about how the team works together.
Review records (0280, 0281) and, since 0313, the discussions of pull requests are on the board. The word "mood" is
taken: it is the face of the mascot. Checky names no author anywhere (0038, the briefing prompt).

No measure of how a team works together has an agreed good direction. A fast merge can be a rubber stamp, a change
request can be care, many comments can be a good discussion or a quarrel. Any weighting into one score would be
made up.

A ledger of fourteen numbers is what one needs to dig in, but not what one reads to draw a conclusion. Most of the
time the CTO wants a higher-level view: which way review spread, review depth, flow and tone went, and whether any
of it calls for a word with the team. Several signals read together say more than one alone: fewer comments with
more merges without an approval is lighter review; fewer comments alone can be cleaner changes.

The tone of a comment is not a word list: "this is wrong" about code is a plain review, "nit" is jargon, sarcasm
has friendly words. A deterministic rule can count reactions and emoji, not read a sentence. Judging every comment
of Kafka (about 8,500 merged pull requests since 2023) with one call each would take hours.

## Decision

- `tone.comment` (decision model, repo frame) reads `github.comment` and asks `ctx.models.jev` two questions per
  comment: `tone` (warm, neutral with plain criticism of code included, tense for dismissive, sarcastic or aimed at
  the person, unclear) and `thanks` (the comment thanks or praises a person or their work). The state is the cleaned
  text and the sort of comment, nothing else. An unchanged comment is never asked again (`input_key`, `earlier`),
  and the same text is asked once per run. The fake answer: words of thanks give warm, a short list of harsh words
  tense, the rest neutral. The answer is a `comment.tone` note, `export=False`.
- `team.harmony` (deterministic, repo frame) reads `change.review` and, optionally, `github.review`,
  `github.discussion` and `comment.tone`. It writes one exported note per repository. Its base is the pull requests
  opened by people with a review record, bucketed by calendar quarter of the merge, as on the bonus page (0282).
- Signals, in a fixed order, in two groups:
  - collaboration: reviewers per pull request, share of active people who reviewed another's pull request,
    effective number of reviewers (1 / sum of squared shares of the pairs of pull request and reviewer), share with
    a change request, review threads per pull request, inline review comments per 100 changed lines, shares merged
    by their author, without approval and thinly reviewed (0281), median minutes to merge.
  - tone: share of positive among positive and negative reactions and emoji, shares of comments read as warm and
    as tense, and of comments that thank or praise, all three among the judged ones: a tone other than unclear
    with a confidence of at least `tone_min_confidence`. `coverage.comments_judged` counts the same set.
- Each signal states the latest full quarter (value and its base `n`), a baseline (the median of the values of
  the four full quarters right before it, fewer when some state none; an empty quarter does not reach further back)
  and a movement `up | down | level | not_enough_data`, level within `level_band` relative to
  the baseline, the edge included. On a baseline of zero a relative band is no band, so there `level_band` is an
  absolute step: one tense comment in thirty or one unapproved merge in twenty stays level. For counts and minutes
  an absolute 0.05 is so small that any real change still moves. A signal itself stays neutral: its movement is up, down or level, never better or worse. There is
  no score.
- On top of the signals, four themes read several of them together by fixed rules, written as pure functions over
  `{signal id: movement}` in one block of `team_harmony.py`. Each theme is `{id, label, reading, flag, sentence,
  question, signals}`: a reading of one or two words, a flag `look | good | none`, one plain sentence that names
  what moved with its figures, a question about the practice only when the flag is `look` (never about a person,
  never blaming), and the ids of the signals it was read from. Readings flag concerns and positives both. The user
  decided this knowing that a judged label is easier to game than a neutral number; the signals stay neutral, so
  the judgement is in one visible place, and each reading can be traced to the movements behind it. A signal
  without enough data gives no sign.
  - Review spread (`reviewers_per_pr`, `share_people_reviewing`, `effective_reviewers`): Broadening (good) with at
    least two up and none down; Narrowing (look) with at least two down and none up; Steady when every signal with
    a sign is level; Mixed otherwise.
  - Review depth (discussion: `comments_per_100_lines`, `threads_per_pr`; bypass: `share_thin`,
    `share_without_approval`, `share_self_merged`). A shallow sign is a discussion signal down or a bypass signal
    up, a deep sign the opposite. Getting shallower (look): at least two shallow signs, more shallow than deep, and
    at least one of them a bypass signal up, because fewer comments alone can mean cleaner changes. Getting deeper
    (good): at least two deep signs, more deep than shallow, and at least one bypass signal down. Steady with no
    sign either way, Mixed otherwise. `share_changes_requested` is in no rule but listed with this theme, so the
    page shows it there.
  - Flow (`median_minutes_to_merge`), read with depth: Faster when down, flagged good only when depth reads
    Steady or Getting deeper; with Getting shallower unflagged, and the sentence says the speed came together with
    shallower reviews; with depth Mixed or Not enough data unflagged without that clause. Slower when up, flagged
    look unless depth reads Getting deeper: then unflagged, without a question, and the sentence says the time went
    into deeper reviews. Steady when level.
  - Tone (`share_warm`, `share_tense`, `share_thanks`, with `share_positive_signs` listed): only the three comment
    signals decide; reactions and emoji are no reading of what people wrote and are at most named in a sentence.
    More tense (look) when `share_tense` is up. Else Mixed, unflagged, when one of `share_warm` and `share_thanks`
    is up and the other down. Else Warmer (good) when one of them is up; a fall in tense is added to the sentence.
    Else Calmer (good) when `share_tense` is down and neither is down, the mirror of More tense. Else Cooler,
    unflagged, when one of them is down, since less praise is no concern by itself. Steady only when no comment
    signal moved. Without a sign on any comment signal: First reading, unflagged, when they have a latest value
    but no baseline, with the warm and tense shares and that there is no earlier quarter; otherwise Not measured,
    with the reason the signals give and what reactions and emoji did.
  - Spread and depth with fewer than two signals with a sign, and flow without a sign, read Not enough data,
    unflagged, with a sentence that says why.
  - `headline`, one sentence from the flags. A theme is readable unless it reads Not enough data, Not measured or
    First reading. "Not enough data yet." when no theme is readable; with nothing flagged, "Steady." when every
    readable theme reads Steady and "Nothing stands out." when one moved without a flag; "Steady, with one thing to look at." or "Two things to look at." with only concerns; "One
    thing is going well." or "Two things are going well." with only positives; "Two things going well, one to look
    at." with both.
  No model writes any of it. Every sentence is a fixed template filled with signal names and numbers, so it can
  hold no login or name. A sentence claims level only for signals that are level and says plainly when the rest
  has no comparison; it gives the two figures of a step at one precision, shares under 1% with one decimal.
  `dashboard/scripts/harmonyThemes.mjs` ports the rules to build the sample export, and
  `tests/fixtures/harmony_themes_cases.json` holds cases that pytest and the dashboard tests both run, so the two
  cannot drift apart.
- Thresholds in the block `harmony` of `config/ranking.yaml`: `min_people` 3, `min_pull_requests` 20,
  `min_comments` 30, `min_signs` 20, `tone_min_confidence` 0.6, `tone_sample_per_quarter` 400, `level_band` 0.05.
  Below one the value is null with a one-sentence reason. A quarter with fewer than `min_people` people who opened
  or reviewed a pull request states nothing: no value, no base `n` and `merged_pull_requests` 0. A quarter with
  enough people states its counts, among them the number of active people as the base of
  `share_people_reviewing`: a team-level headcount, no name. The payload states the rule in words (`rule`) and the numbers
  (`thresholds`).
- Team level only: logins are read to count people and pairs, and never written. The note holds no login, no name
  and no row per person. Its sources are up to 50 review records of the latest full quarter, the first by note id,
  and neither the export (0313) nor `checky ask` follows them: retrieval takes no step down from a `team.harmony`
  note.
- Caveats in the payload: the measures describe recorded activity, not how the team feels; a tone is one model's
  reading of one comment without context; talks, chat and pair work leave no trace; how many comments were judged,
  or that tone was not measured; reactions include outside readers; bots and small quarters are left out.
- `news.facts` and `briefing.today` do not read `team.harmony`.

## Consequences

- With `--llm off` the collaboration signals and the share of positive signs are filled, and the three shares of
  judged comments say that the tone was not measured.
- A judged sample of 400 comments a quarter costs about 400 small Jev calls per quarter on the first run and only
  the new comments after that.
- In a team of three or four people a team figure still points at people. `min_people` is a floor, and a larger
  one can be set per repository.
- Nobody has checked yet how Jev reads review jargon. `share_tense` should be checked by hand on about 50 judged
  comments before anyone acts on it.
- On repositories where committers merge the work of contributors from forks, self-merge and merge without approval
  describe the committer workflow, not the team.

- The card of the CTO briefing shows the headline and the four themes; the numbers are on the team page behind a
  click, grouped under the theme that reads them. A note without themes, from an older export, shows the page
  without the theme layer.
- A judged label invites working towards the label: a team that wants "Broadening" can add reviewers who do not
  read. The sentence names the figures behind each reading, so the label can be checked against them.

## Alternatives rejected

- One composite harmony score: the signals have no agreed direction, so the weights would decide the answer.
- Only neutral numbers, no reading: true to each signal, but it leaves every conclusion to the reader, who mostly
  wants one.
- Readings written by a model: not traceable to the signals and not the same on every run.
- A word list for tone: it reads criticism of code as hostility and misses sarcasm.
- Judging every comment: hours of calls on Kafka, and the share of a quarter is stable on a few hundred.
- Rows per person, or the most active reviewers by name: against 0038 and the briefing, and it turns a team
  question into a ranking of people.
- Naming the kind `team.mood`: "mood" is the face of the mascot.
