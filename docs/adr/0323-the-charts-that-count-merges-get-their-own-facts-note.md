# 0323. The charts that count merges get their own facts note

## Status

Accepted. Builds on 0137, 0252 and 0322.

## Date

2026-11-29

## Context

The page "Insights" (0322) gets a chart of the merges that reach the most modules. The dashboard reads only the
export, and the export holds a change only when another note points to it (0137): the export of Artemis in this repository has 614
changes, while 289 changes were merged in the last 30 days alone and 3,202 since the cutoff. A view cannot count
merges from that.

The facts of the briefing (`news.facts`, 0252) see every change, but a `briefing.today` note names the id of the
facts note it was written from. A new field there gives every facts note a new id, makes every briefing stale and
asks the model again for each role and comparison.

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
- The page highlights the row of the change "Look first" names (0322), when it is among the rows.
- The note holds no name, no login and no key of a person.

## Consequences

- An export written before the thinker ran has no such note. The page then draws no chart for it.
- The imports are those of the newest snapshot. A file a merge changed that is gone by then has no importer, so
  an old merge of a long comparison can show a smaller reach than it had on its day.
- The window code is in two modules. A change to the window of `news.facts` must be made in both; the test
  that compares the two counts fails when one is forgotten.
- The four tiles of the mockup under the chart (merges, without approval, API endpoints, in a release) are not
  built: the briefing shows merged changes and approvals as key figures, and the endpoints as a topic.
