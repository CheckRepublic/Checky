# 0336. Per-module facts for the colours of the map get their own note

## Status

Accepted. Builds on 0137, 0281, 0314, 0326 and 0330.

## Date

2026-11-29

## Context

The module map shall colour each module by a measured fact: how many of its files a test refers to, how many
files only one person changed, how many bug fixes it got per 1,000 lines, how many of its pull requests were
reviewed thinly, and which modules change together. The dashboard reads only the export. The export holds a
change, a review record (`change.review`) and an issue only when another note points to it (0137), the per-file
tables of `code.test_map` and `history.ownership` sit in attachments, and a view cannot join them to the files of
a module. So a view cannot count these facts.

The notes that already exist feed other thinkers: a new field there gives them new ids and makes their readers
run again, and some of those readers ask a model. Review records and the ownership table name people, and Checky
names no person (0314).

## Decision

- A new thinker `module.facts` (deterministic, snapshot frame, stage 3, no model) writes one note of the new kind
  `module.facts` per key snapshot that has a dependency graph, in the frame of that snapshot. A snapshot frame
  runs at key snapshots only (`detail = "key"`, the default of the framework), and the dependency graph is a
  required input, so a key snapshot without a graph gets no note. The kind is exported whole, as every new kind
  of a key frame. No existing thinker, kind or payload changes.
- The window is the 365 days before the date of the snapshot, as `commits_12m` of `history.churn`. A merged change
  counts when it was merged inside it. The change that holds the snapshot commit counts inside: its merge time can
  lie seconds after the commit date (on Artemis two seconds at the newest snapshot).
- One entry per module of the graph, sorted by name: production files and lines from the graph, tested files from
  the attachment of `code.test_map` (a direct import or HTTP call), files with exactly one author from the
  attachment of `history.ownership` (its own window), merged changes, bug fixes and bug fixes per 1,000 lines,
  reviewed pull requests of people (no bots) and the thin ones (`change.review.thin`). A share of thin reviews
  needs five reviewed pull requests.
- A module of a change is a name in `change.modules` that is a module of the graph. A review record counts for
  the modules of its change.
- Bug rule: a merged change is a bug fix when one of its labels is "bug" or "bugfix" (case does not matter), or
  when it names an issue with the label "bug". The note states the rule in one sentence. Bugs are not measured
  (`bugs_measured` false, `bug_fixes` null) when no change carries such a label and the board has no issue.
- Co-change at module level: the merged changes of the window that touched two to eight modules count; a change
  across more modules is a sweep and only counted (`skipped_wide`). A pair needs five shared changes. Its share
  is the shared changes over the changes of the less changed module. `depends` says whether the graph has an
  edge between the two. At most 200 pairs, strongest first.
- A missing input gives null fields, never a failure: no test map, no ownership table, no review records, no
  issues (a repository such as Kafka). `coverage` says which inputs were there.
- `change` is read in the scope `history` (0330): a lone commit authored after the snapshot is no input of an
  older snapshot. A change from a pull request has no commit subject, so the scope keeps it, and a new merge runs
  the older snapshots again. They then write the same note with the same id; the cost is a fraction of a second
  per snapshot and no model.
- Privacy: review records and the ownership table are read to count. The note holds counts, shares and booleans:
  no name, login, e-mail hash or key of a person.

## Consequences

- The map can colour modules by test reference, single authors, bug fixes, thin reviews and co-change, from the
  export, for every key snapshot.
- On Artemis (68 modules at the newest snapshot) one run takes under half a second; the six key snapshots take
  about two seconds.
- The bug count depends on labels. A team that does not label bug fixes and names no bug issue shows few fixes;
  `bugs_measured` is true as soon as one label or one issue exists, so a low count can mean poor labelling.
- A test reference is no coverage measurement (0273), and one author in the window is no statement about who
  knows the code.
