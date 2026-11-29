# 0326. The charts that count merges get their own facts note

## Status

Accepted. Builds on 0137, 0252 and 0325.

## Date

2026-11-29

## Context

The page "Insights" (0325) gets two charts: the merges that reach the most modules, and who carries the busiest
areas, month by month. The dashboard reads only the
export, and the export holds a change only when another note points to it (0137): the export of Artemis in this repository has 614
changes, while 289 changes were merged in the last 30 days alone and 3,202 since the cutoff. A view cannot count
merges from that.

The facts of the briefing (`news.facts`, 0252) see every change, but a `briefing.today` note names the id of the
facts note it was written from. A new field there gives every facts note a new id, makes every briefing stale and
asks the model again for each role and comparison.

The second chart is about people. Checky names no author anywhere, and a team figure of a very small team points
at a person (0314).

## Decision

- A new thinker `insights.facts` (deterministic, pair frame, stage 5, no model) writes one note of the new kind
  `insights.facts` for every key pair that ends at the newest snapshot, beside the `news.facts` note of that
  pair. The kind is exported whole. `news.facts` and `briefing.today` do not change.
- Its window is the window of `news.facts`: the same times, and the change that is a commit of the pair counts
  at that commit. The thinker reads the window with the same code, and a test holds the two counts of merged
  changes against each other.
- The field `widest` holds the modules of the newest snapshot with their group from the repository file, and up
  to six merged changes of the window, the one that reaches the most modules first.
  - A merge changed a module when the change names it and the module exists at the newest snapshot.
  - A module imports a changed file when one of its production files imports a file the merge changed, by the
    file edges of the dependency graph of the newest snapshot, and the merge did not change the module itself.
    The file level costs one pass over the edges (38,669 on Artemis), so the coarser module level is not used.
  - The reach of a merge is the number of both. Rows are sorted by reach, then by file paths. A merge that
    reaches no module gets no row; `rest` counts the merges without a row and what they reach.
- A row carries the warning signs the briefing already measures, by the same limits: a large change, a merge
  without an approval, a change to a file of a ranked hotspot finding, an AI marker. `sign_kinds` lists the
  kinds that are measured for the window, and the legend counts those. No new kind of sign is made up.
- The page highlights the row of the change "Look first" names (0325), when it is among the rows.
- The field `areas` is about the whole history up to the newest snapshot, so it is the same in the note of every
  comparison. It is stored in each of them, because the page reads one note per comparison.
  - An area is a module of the newest snapshot. A module whose name starts with the name of its group and a
    hyphen is folded into the area without that start, so on Artemis `client-exam` and `exam` are one area. A
    merge counts once for every area it changed. The rows are the 14 areas with the most merges.
  - The person behind a merge is the login of the author of its pull request, else the first author name of
    the change. Merges of bots and merges without a known author are not counted.
  - A cell is one UTC month, from January 2025 to the month of the newest snapshot. It states the share of the
    person with the most merges of that month among the merges of the area in that month, and nothing with
    fewer than 3 merges: one or two merges give 50% or 100% and say nothing.
  - "Recent" means the last four months up to the month of the newest snapshot, in every place. The top author
    of an area is the one person with the most merges of the area in them; with a tie there is none. A cell is
    marked when that person has the most merges of its month.
  - `same_top`: of the areas with 20 or more merges in the recent months, the largest number that have one and
    the same top author.
  - The labels "one person" and "team" come from the CODEOWNERS file of the newest snapshot: the owners of
    most files of the area, by the last rule that matches a file. One user is "one person"; a team or several
    owners are "team". `owner_is_top` counts the rows whose only owner is the top author of that area. Without
    a CODEOWNERS file there is no label and no such figure.
- Privacy: the thinker reads logins and names to count, and writes none. The note, the export and the page hold
  shares, counts and booleans: no name, no login, no key and no hash of a person. No row says whether its top
  author is the person CODEOWNERS names; only the count over the rows is stated. With fewer than three people
  in the months of the chart there is no area chart. The page says "one person", "team" and "the same person".

## Consequences

- An export written before the thinker ran has no such note. The page then draws no chart for it.
- The imports are those of the newest snapshot. A file a merge changed that is gone by then has no importer, so
  an old merge of a long comparison can show a smaller reach than it had on its day.
- The window code is in two modules. A change to the window of `news.facts` must be made in both; the test
  that compares the two counts fails when one is forgotten.
- A person who merges through pull requests and also commits directly counts as two people, because nothing on
  the board joins a login to a name. On Artemis 996 of 6,289 changes have no pull request.
- The CODEOWNERS file is public. A reader who knows it can tell from "one person" and from the count of named
  top authors who carries an area. The page states nothing beyond what that file and the merge history show.
- The four tiles of the mockup under the chart (merges, without approval, API endpoints, in a release) are not
  built: the briefing shows merged changes and approvals as key figures, and the endpoints as a topic.
