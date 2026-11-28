# 0199. The write gate checks code mentions, whole names and every spelling of a reference

## Status

Accepted. Refines 0180 and 0181.

## Date

2026-11-28

## Context

The typed check of 0180 still let unsupported claims pass:

- "PRs #13013 and #42" named 42 as a pull request, because the label covered only the first number.
  "pr #42" and "PULL REQUEST #42" passed, because the label was matched by case.
- A back-ticked name passed when it was a part of a longer name of the pack: `Schedule` for `Scheduler`,
  `HistoryRepo` for `OrderHistoryRepository`.
- "commit 1234567" passed, because a hash was only recognised with a letter in it.
- A file with a line in plain prose ("src/billing/InvoiceAdapter.java:100") was checked only by the thinkers
  that asked for it (0181), not by the gate. A file name with several dots ("ghost.component.ts:991") was not
  recognised at all.

## Decision

- A pull request label covers every number of its list, in any spelling and case, also with a colon or the
  marks of Markdown emphasis behind the label ("**Merged PRs:** #12 and #14") and with a short note in
  brackets behind an item ("#12 (implementation) and #14 (tests)"). A number without "#" goes
  on the list only after a plural label. It is a count, and ends the list, when the word after it is one of
  the listed words for what is counted ("2 commits", "3 regressions"), the singular of one behind the
  number 1 ("1 file"), or "of them", "of these", "of those", "of which" ("2 of them"). "of" alone is no
  count: "PRs 12 and 14 of the series" names two pull requests. One word such as "more" or "other" may stand between ("2 more commits"),
  and alone it says nothing ("PRs 12 and 99 further reduce latency" checks 99). In "PR #13013, 2 modules changed", "PRs #12, #13, and 2 commits" and "PRs
  #12 and #13 and 2 commits" the 2 is a count. Before any other word it is a pull request, after a comma and
  after "and" alone: "PRs 12 and 99 changed billing", "PRs 12, 13, and 14 changed the build", "PRs 12 and 99
  address the same regression". The list is closed on purpose: a rule on the ending of the word took verbs
  such as "address" for plural nouns. A count of something that is not on the list is checked as a pull
  request and refused, and the reason tells the model to write the number with its noun differently.
- A name stands in the pack only as a whole name: the sign before and after it is no letter, digit or
  underscore. This holds for back-ticked names, file paths and code names.
- A hash of digits only is a commit when the word "commit" stands before it.
- The gate runs the check of code mentions on every model text: a file with a line needs a place of the pack
  that covers the line, and a file path must stand in the pack. For the kinds `adr` and `topic`, whose packs
  hold no code of their own, a code name without back-ticks must stand in the pack too.
- A file with a line may name a range ("Scheduler.java:10-90") or use the form of a link
  ("Scheduler.java#L10-L90"), also at the end of a whole address and with a dash of any length. One place of
  the pack must show the whole range. A range that runs backwards is refused. A short path names the end of
  a known path.
- A whole address ("github.com/<owner>/<name>/blob/<revision>/<path>", with or without lines) states a
  repository, a revision, a path and maybe lines. One place of the pack must show all of them together: its
  repository, its commit, its full path and, when lines are cited, lines that cover them. The gate keeps
  every place of the pack with the commit and the repository of that same place (`Place`). The lines of one
  commit do not vouch for another commit of the pack, and a repository that some text of the pack mentions
  does not vouch for a link. A revision that is no commit of the place, such as a branch name, is refused.
  A query between the path and the lines ("?plain=1#L90") hides no line, and the path is read as the
  repository spells it, also from its escaped form ("%5Brepo%5D"). A note that shows a file as a whole, such
  as an API description with a locator without lines, vouches for an address without lines and for no line.
  Only a locator does that. A path inside a payload without lines does not: the file list of a commit names
  also the files the commit deleted.
- The text inside the blocks of an answer (every `text` and `title`) is model text like its title
  (`text_trees` of the kind). The query of a block is no text: its filter selects notes and states nothing.
- File names may have several dots, and endings up to twelve characters ("application.properties"). A file name without a folder counts as a file when it has a code ending
  such as `.java` or `.ts`. Endings that are also product names (`.js`, `.md`) are left out.

## Known limits

These true texts are refused. Each was tried with a looser rule, and each looser rule let an unsupported
citation pass, so the strict reading stays. A thinker that runs these checks before it emits (the model
thinkers do, through `ask_checked`) gives the model the reason and asks once more. A text that reaches the gate
without that step is refused there: the run ends as partial, and the next invocation asks again.

- A count behind a label with a colon: "Merged PRs: 37", "Open pull requests: 5". The number is read as a
  pull request. A rule that took it for a count also took "Fixing PR: 14" for one.
- A count of further pull requests: "PRs #12, #13, and 3 other PRs". "PRs" and "pull requests" are not on the
  list of counted things, because "PRs 12 and 14 pull in the same dependency" names two pull requests.
- A whole address without lines inside back-ticks, bold or italics: the closing mark is read as part of the
  path. Stripping the marks also accepted a path that really ends in such a sign.
- A count of something that is not on the list of counted things ("and 2 services") is checked as a pull
  request.
- A whole address with lines inside back-ticks: the address passes the check of addresses, and the
  back-ticked text is then also read as a name of code and refused.

## Consequences

A model thinker that wants a second request runs the same functions before it emits. A judgment may still
name a common word with a capital inside it ("JavaScript") without back-ticks: the name check without
back-ticks is not applied to judgments, because their packs are code and such a word would cost the judgment.

## Alternatives rejected

The name check without back-ticks for every kind: it refuses judgments for common words.
Keeping these checks in the thinkers only: a thinker that forgets them writes unsupported text.
