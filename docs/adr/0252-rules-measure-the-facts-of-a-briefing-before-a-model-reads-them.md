# 0252. Rules measure the facts of a briefing before a model reads them

## Status

Accepted. Extends 0155, 0189 and 0251. Refined by 0329 and 0346.

## Date

2026-11-28

## Context

The briefing of the day (0253) tells a reader what happened since a comparison point: since the day before,
since 30 days ago, since February 2025 (0251). A model writes it. A model weighs and connects well, and it
counts badly. So every number of the briefing has to exist before the model starts, in a note the model can
only copy from.

A trial on the board of Artemis, with daily snapshots for 13 days, showed where plain counting goes wrong:

- Issues and pull requests carry their own time, not the time of a commit. On the server the watcher fetches
  them every hour, and a new head comes only with a new commit.
- An AI marker carries the date of the merge for a merged pull request. A count by that date counts a pull
  request on the day it was merged, not on the day it was opened.
- Between the day before and the head, the references between modules went from 19151 to 20511, while the
  dependencies between modules went from 790 to 789. The number of references counts file pairs. It jumps
  when a file is split or a large change is merged.
- The rule `module-api-access` has 201 breaking imports in 60 module pairs at t0, and only 40 of the pairs
  are findings there, because findings are capped per rule (0155). A comparison of the findings alone would
  call pairs "new" that were cut before.
- Two detectors sit at the cap of 40 findings at the head. Their number cannot rise, so the number of findings
  says nothing about a trend (0189).
- 17 changes were merged in the last day, and 9 are merged on a usual day. Without the second number a reader
  cannot tell a busy day from a normal one.

## Decision

- A new thinker `news.facts` (`type = "deterministic"`, level 3, stage 5, frame `pair`) writes one note of the
  kind `news.facts` for every key pair that ends at the commit of the newest snapshot, and nothing for any
  other pair. The payload is the docstring of `NewsFacts` in `src/checky/kinds/stage5.py`.
- Two clocks. Rule breaks, structure, findings and endpoints compare the two commits. Issues, pull requests
  and merged changes carry their own time: an event is inside when `events_from < t <= events_to`.
  `events_from` is the date of the earlier commit, `events_to` the date of the later commit (see "The event
  span ends at the later commit" below). GitHub stamps a merge a second after the date of its commit, so the
  change that is a commit of the pair counts at that commit: before the span for the earlier commit, inside it
  for the later one. No clock of the machine is read.
- The window names its two days as a reader does, with the weekday (`from_day`, `to_day`: "Thursday 26 Nov
  2026"). The labels of the repo file are internal names and stay in `compare`, `from_label` and `to_label`.
- A unit agrees with its number: with `of` when it is set, else with `value` ("1 issue", "1 of 17 changes").
- Five key figures in a fixed order: new rule breaks, merged changes, new bug reports, pull requests opened
  with an AI marker, merges without an approval. A figure that cannot be measured has the value null and a
  hint that says why ("No written rules found", "No issues on GitHub", "No pull requests on GitHub",
  "Reviews are not fetched").
- A pull request counts on the day it was opened, never on the date of its marker.
- A new rule break is a module pair that breaks a rule at the later snapshot and not at the earlier one. This
  is used only when every breaking pair of the rule is a finding at both snapshots. Else the true numbers of
  the two `rule.check` notes are compared, and the note says so in the entry.
- "Usual" is the same count before the window. A window of two days or less: the median per day of the 30 UTC
  days before it. A longer window: the count of the span of the same length directly before it. There is no
  "usual" with less than 14 days of history or with less history than the window is long. The history starts
  at the first event of the kind that is counted.
- "Unusual" has fixed limits, as constants with a reason each at the top of the module. A count of a short
  window: at or above the 95th percentile of the days before and at least 3. A count of a long window: 1.5
  times the span before and at least 5 more. A share: at least 8 items, twice the usual share and 10 points
  above it. The share of AI markers also needs 3 different authors.
- Candidates have a tier: 1 a written rule or the structure is worse, 2 one change needs a look, 3 a rate,
  4 standing. They are sorted by tier, then by a fixed order of types. Each names the roles it is for.
  A candidate with nothing in it is not written.
- The number of references between modules is never a candidate. Counts of findings are never a state or a
  trend. Single findings are named as new or gone, for detectors below the cap at both snapshots, and only
  when the thinker that wrote the finding also wrote findings at the other snapshot (0189). The cap is the one
  the detector ran with at that snapshot (0246); without a recorded cap a detector counts as at its cap.
  `detector.rules` writes up to the cap per rule, so each rule is held against the cap on its own, and its rule
  is read from the finding key (`rule_violation:<rule>|<source>|<target>`). The two cycle
  detectors are left out: their key is the member list, and the structure candidate covers them.
- A large change is one with at least as many files as the 99th percentile of the changes merged in the 90
  days before `events_to`. Fewer than 30 changes in that time give no candidate.
- The lines of the last 14 days come from the relative snapshots (0251). A pair does not see them, so the
  thinker reads them from the board and puts the ids of these notes into its fingerprint.
- The sources of the note are the `rule.check` notes and the notes its entries name: the first entry of every
  candidate, then the second, and so on, 49 at most.

Data for the map of changes and the file chart. The note carries two more payload fields, written with every
note (thinker version 1.1.0). `landed` has one entry per module at the newer snapshot, sorted by module: its
lines of code (`module.loc`), the merged changes of the event span that touched it (`change.modules`, one
change counts once per module), and `news`: the candidate types `rule-break` and `structure` whose modules
hold this module. A candidate with the direction `better` does not count, because the map marks a module with
news as trouble. A cycle item names every member of the cycle, so one module that joins a cycle marks all
members. `files` has the 300 files with the highest value in the file table `file.hotspot` at the newer
snapshot (equal values: by path) and every file of a ranked hotspot finding there, sorted by path: the commits
of the twelve months before (`file.churn_12m`), the complexity (`file.complexity`), the rank of its hotspot
finding or null, and whether a merged change of the event span changed it (the files of the `git.commit` notes
in `change.commits`). Both fields are empty when the newer snapshot has no such metrics. They are measured data
for two charts. No sentence is built from them, they add no sources, and `briefing.today` does not send them
to its model: its request names the fields it sends, and its number check leaves these two fields out, so a
number that only a chart holds cannot pass in a text.

The event span ends at the later commit (thinker version 1.3.0). Every figure, candidate, series and "usual"
reads only the events up to the date of the later commit. A bug report that comes after that commit shows with
the next commit. The reason is the cost. On the server the watcher fetches the GitHub cache every hour
(`src/checky/commands/watch.py`). With a span up to the newest event, every new issue or pull request changed
this note, and `briefing.today` asked its model again for the six briefings of the three comparisons (0253),
up to once an hour (in each hour with a new issue or pull request) and without a new commit. On the server that
model is Opus (`deploy/models.yaml`), and the watcher has 10 USD a day (`deploy/compose.yaml`). On the Artemis
rehearsal the six briefings took 127,911 input and 11,211 output tokens, 0.37 USD with Sonnet. At the Opus prices
of `config/models.yaml` that is an estimated 0.74 USD. In a day with 24 such hours that is about 18 USD: almost
twice the budget of the watcher. Between two commits a new note still comes from a
change to an issue or a pull request of the span, for example a closed issue, a new label or a later merge: the
note names these notes by their ids, and a label decides what counts.

## Consequences

- Measured before version 1.3.0, with the span up to the newest event: on the trial board the note of "the day
  before" holds 17 merged changes against a median of 9 a day, and 4 bug reports against 1 a day, which is not
  unusual: two of the days before had more, 10 and 6. 6 of 15 pull requests opened carry an AI marker against 28
  of 327 in the 30 days before, from 3 authors, which is unusual. The note of "30 days" holds 77 bug reports
  against 47 in the 31 days before, which is unusual.
- Against t0 the rule `module-api-access` shows as "200 fewer imports break the rule: 201 at t0, 1 at head",
  not as findings that are gone.
- The model does not count. `briefing.today` checks every number with two or more digits in its text against
  this note and the notes it names (0253).
- The note points to the notes of its entries, so the export keeps them, also drift items below the limit per
  type and changes, pull requests and issues, which are not exported on their own (0137). A page can link each
  entry. With fewer than 50 sources no link is replaced by a count.
- A relabelled snapshot or another cap runs the thinker again: the labels and the caps the detectors ran with
  at both snapshots are in the fingerprint.
- A new sort of news needs a new candidate type here, in the page and in the briefing. That is intended: the
  list of types is the contract between the three.
- The four runs on the Artemis board (three notes) took about 5 seconds together.

## Alternatives rejected

- Let the model count from the raw notes: a model miscounts, and nothing could check its numbers.
- End the event span at the newest event on the board: every new issue between two commits gives a new note,
  and the briefing asks its model again every hour (see above).
- A z-score for "unusual": a day has small counts with many zeros. A median and a percentile hold there.
- One limit for all windows: three bug reports are many for a day and few for 30 days.
- The number of findings as a key figure: it is capped per detector, so it stops rising when it matters.
- The number of references as a sign of coupling: it follows the number of files, not the design.
- Light snapshots in the pair for the lines: a pair sees its two snapshots. Reading the daily notes from the
  board with their ids in the fingerprint keeps the frames as they are.
