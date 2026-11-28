# 0274. Churn and ownership follow a rename

## Status

Accepted. Refines 0040 and 0047. Supersedes 0190 in part.

## Date

2026-11-28

## Context

History was counted per path (0040). The commit notes come from `git log --no-renames`, so a rename is a
delete plus an add, and a file that moved started at zero. Measured on the three repositories:

- Artemis has 12,342 pairs of renamed files in 355 commits since 2023. At head 750 of the 6,667 production
  files had commits at an earlier path in the twelve months before, 1,712 commits in all. At t0 it was
  1,326 of 3,505 files and 3,678 commits: the server had been restructured five months before, so in the
  table of hotspots a server file had five months of history and a client file twelve.
- Kafka: 26 files and 53 commits at head, 138 files and 571 commits at t0. Hadoop: none at head, 22 files
  and 25 commits at t0.
- The move itself counted as a commit of the file. In Hadoop at head three files of `hadoop-gcp` were
  hotspots with one commit in twelve months, and that commit moved the module and changed nothing in them.
- An earlier version followed renames for ownership with one map of paths along the walk of Git. The
  counts then depended on the order in which Git visited merged branches (0190).
- Ownership per path named an author for the path, not for the file. Artemis at head had three knowledge
  islands, all with the same maintainer: `Lti13Service.java` with 20 of 24 commits,
  `programming-submission.service.ts` with 21 of 25 and `course-scores.component.ts` with 12 of 15. With the
  earlier paths of these files he made 24 of 45, 24 of 37 and 21 of 41 commits, among 10, 9 and 13 authors.
  `git log --follow` gives the same numbers.
- The rule "a year at the current path" (0190) shut out every file that had moved in the last year, whoever
  wrote it. 33 of the 134 hotspots of Artemis at head were younger than a year at their path. Six of them
  had a top author with the share and 5 commits, the same maintainer each time, and only the age of the
  path kept them from being islands (`LocalVCServletService.java` with 31 of 34 commits at a path of six
  months, 52 of 93 with its earlier paths).

## Decision

- The churn row of a file counts the commits to its earlier paths: `commits`, `commits_12m`, `added`,
  `deleted`, `authors` and `last_change`. The row names the earlier paths that have a counted commit in
  `earlier_paths` and says in `commits_12m_earlier` how many of its `commits_12m` were made there. An
  earlier path without a counted commit is not named. The commits per module follow the file: a commit
  to an earlier path counts for the module the file is in now.
- The ownership row follows the file in the same way: its authors, the top author, the share and the number
  of commits count the commits to the earlier paths, among the ancestors of the snapshot as before.
  `first_change` is the first counted change of the file in the window at any of its paths. The ownership
  note says `follows_renames`. Which commits count for ownership does not change otherwise.
- A knowledge island needs a year of this history: 365 days since `first_change`, at the current and the
  earlier paths. This replaces "a year at the current path" of 0190. The thresholds of the island stay as
  they are. The island says "(renames are followed)". For an ownership note without `follows_renames` it
  keeps the text of 0190.
- A rename is a pair of a deleted and an added file that Git reports for a commit among the ancestors of
  the snapshot, with the similarity of 50 percent and the search limit of 1,000 files that are the defaults
  of Git. Both are stated in the call, so a setting of the user cannot change the result. `history.churn`
  reads the pairs once per run of the program (`GitRepo.path_history`). The commit notes do not change.
- The thinker walks the commits from the newest to the oldest, by author date. A map says for each path
  which file of the snapshot lived there at that time. On the way back over a rename the earlier path
  takes over the file of the later path. This one rule covers the cases:
  - A chain of renames is followed to its start.
  - A rename that was undone counts every commit once.
  - A new file that takes the path after the old one moved away starts with its own first commit. The
    commits before the rename stay with the file that moved away.
  - When a file is split, Git pairs the deleted file with one of the new ones, and that one keeps the
    history. A file that was copied out of one that stays starts new.
- Two commits of the same second are walked in the order of Git, so a rename and a change of one second
  stay in order. Before, the hash decided, so the two were counted or not by chance.
- A rename that left the content unchanged (similarity 100 percent) is no commit of the file, for churn
  and for ownership. A rename that also changed the file counts once.
- The order is by date and not by the walk of Git, so the result does not depend on the order of the
  parents of a merge (the reason for 0190).
- A renamed file is one file of its commit for the limit `cochange_max_files` of co-change, as `git show`
  lists it. The commit note holds two entries for it, so a commit with 55 entries and 5 renames was left
  out although the texts say "at most 50 files".
- Co-change stays at the current path. Following renames there would change another detector, and that
  needs a decision and a check of its own.
- A hotspot says how many of its commits were made at an earlier path ("16 of the commits were made at an
  earlier path of the file (renames are followed)") and has the number in `measures.commits_12m_earlier`,
  because `git log` of the current path alone shows fewer commits. A hotspot without such a commit in the
  twelve months says nothing, also when the file was renamed before. The churn note states the rule and
  the number of files with an earlier path.
- The text of the module churn says that it counts the production files of the module also at their
  earlier paths.

## Consequences

Measured against the version before, at t0 and at head of the three repositories:

- Artemis at t0: 20 of the 71 hotspots change, 15 of the first 40. All 20 that come in are server files that
  the restructuring had moved (`Exercise.java` 5 to 19 commits, `GitService.java` 4 to 20).
- Artemis at head: 8 files come in and 7 leave the 134 hotspots, 4 of the first 40 change
  (`markdown-editor-monaco.component.ts` 23 to 39 commits, `communication.service.ts` 6 to 22, `Course.java`
  19 to 26, `monaco-editor.component.ts` 15 to 22). The 7 that leave are among the ranks 124 to 134.
- Kafka: one hotspot changes at head (`ConsumerSubscriptionState.java`, renamed five weeks before, 1 to 8
  commits) and two at t0. Hadoop at head: the three files of `hadoop-gcp` and the file at rank 158 leave,
  and four files with one commit come in at the last ranks. Two findings "hotspot without a direct test
  reference" on files of `hadoop-gcp` go with them. At t0 the last rank changes.
- Knowledge islands: Artemis at head has none instead of three. With the earlier paths the share of the
  maintainer in the three files is 53, 65 and 51 percent, and the rule asks for 80. Hadoop at t0 keeps its
  four islands with the same numbers: none of the four files has an earlier path in the window. Their text
  now says "(renames are followed)". Kafka, Hadoop at head and Artemis at t0 had none and have none.
- Of the six hotspots of Artemis at head that the year at the path held back, five lose the share with their
  earlier paths (`UserService.java` 24 of 26 to 40 of 78, `GitService.java` 19 of 21 to 45 of 81). Two
  hotspots have the share and 5 commits now, with 14 of 17 and 13 of 16 commits, and both files are younger
  than a year. 14 of the 135 hotspots are younger than a year, instead of 33 of 134.
- A commit over hundreds of files still counts for ownership like any other, now also at the earlier paths.
  The same maintainer is the top author of 130 of the 135 hotspots of Artemis at head (127 of 134 before).
  Whether such a commit says who knows a file stays open.
- The churn rows at head equal a replay in the order of Git for every file of the three repositories.
  `commits_12m` of 140 hotspots equals a count with `git log --follow` that leaves out the renames without a
  change: the first 20 at head in each repository and the 40 written ones of Artemis and of Kafka at t0, 32
  of which have commits at an earlier path.
- Ownership of the hotspots was checked against `git log --follow` as well: 371 of 377 files at head and 293
  of 298 at t0 have the same commits, the same commits of the top author and the same first change. Of the
  11 that differ, 6 are files that `--follow` traces through a copy (`FileUtil.java` out of
  `FileService.java`), 4 differ in the commits of the top author only (one author under two names), and 1 is
  a path that was deleted and added again, where `--follow` counts the deletion.
- A written hotspot names commits at an earlier path where there are some: 8 of the 40 at Artemis head, 25
  of 40 at Artemis t0, 4 at Kafka t0, none at Kafka head and in Hadoop. 119 of the 135 hotspots of Artemis
  at head had an earlier path since 2023, and 33 of them commits there in the twelve months.
- Counting a renamed file once lets 12 commits of Artemis, 9 of Kafka and 2 of Hadoop count for co-change
  that were left out before. Artemis at head gets one more hidden coupling: `Constants.java` and
  `app.constants.ts`, with 8 shared commits, which is the minimum. Two hidden couplings of Kafka at head
  gain one and two shared commits. No pair is lost.
- Other readers of the churn note change with it. Emerging hotspots between t0 and head: Artemis 3 to 2
  (`Lti13Service.java` and `AuthorizationCheckService.java` are no longer new, `exam-students.component.ts`
  comes), Kafka 6 to 5, Hadoop 57 to 58. The churn of a module changes for 26 of the 46 modules of Artemis
  at t0 (`programming` 120 to 253 commits, `core` 109 to 229) and 26 of 67 at head, for 13 of 35 of Kafka at
  t0 and 3 of 39 at head, for 2 and 1 of Hadoop. It feeds the activity of the ranking.
- 31 files enter a set of hotspots with commits at an earlier path. The pairs behind them are true: 25 moves
  that kept the file name, 5 renames of the same class (`metis.service.ts` to `communication.service.ts`),
  and one split (`HeartbeatRequestManager.java` of Kafka, whose history the new abstract class keeps).
- Files that count fewer commits than before are those that moved unchanged in the twelve months and
  paths that a new file took: 136 production files of Artemis at head, 36 of Hadoop, 6 of Kafka.
- The hotspot value is a product of two percentiles, so a file whose commits did not change can move by a
  rank. In Kafka at head this swaps the last of the 40 hotspots that are written:
  `InternalTopologyBuilder.java` (complexity 428, 8 commits, unchanged) leaves and
  `StreamsMembershipManager.java` comes in.
- Git pairs by similarity, and a small file is mostly its license header or the frame of its framework.
  False pairs found by reading the pairs whose names differ most: in Artemis `course-exams.route.ts` to
  `course-lecture-details.route.ts` and `programming-exercise-difficulty.component.ts` to
  `programming-exercise-mode.component.ts`, in Kafka `GroupAssignment.java` to `package-info.java`,
  `SnappyFactory.java` to `NoCompression.java`, `NotDirectoryException.java` to `MetadataLeafNode.java`,
  `NotFileException.java` to `MetadataNodePrinter.java`, `Initable.java` to `HttpRequestFormatter.java` and
  `ErrorEventHandler.java` to `CachedSupplier.java`, in Hadoop `UTCClock.java` to `Clock.java`. Their
  similarity is 55 to 68 percent. Such a file gets the few commits and the authors of an unrelated one.
  None is a hotspot.
- The order by date has two limits. A change of the earlier path that is dated after the rename, on a branch
  that was merged later, is not counted. A commit to the later path that is dated before the rename, after a
  rebase that kept its date, is not counted either. In the three repositories 52, 32 and 20 commits are
  dated before their parent, and none of them shows in a row.
- `added` and `deleted` of a rename that changed the file hold the whole file, as before.
- Git finds the pairs of a large move by the names of the files since version 2.31. An older Git gives up
  the search above the limit and reports only the files that moved unchanged.
- Run time: `history.churn` takes 23.0 instead of 13.6 seconds for the 28 snapshots of Artemis, 16.5
  instead of 12.6 for Kafka and 8.6 instead of 5.2 for Hadoop. The search for renames is 1.7, 0.7 and 0.2
  seconds of that, once per run of the program. The rest is the walk. `feed.git` is unchanged.

## Alternatives rejected

- The pairs in the commit notes: every commit note with a rename would change, and with it the input of
  every thinker that reads commit notes, also of those that pay a model.
- `git log --follow` per file: one walk of Git per file (0040).
- Follow the renames in the order of the walk of Git: depends on the order of merged branches (0190). The
  order of Git is used only between commits of the same second.
- Follow the rename for churn and keep ownership at the current path, as 0190 had it: the hotspot and the
  island of one file would count different histories. See the three islands in the context.
- A similarity of 70 percent: it drops every false pair found, but also a file that was renamed and
  reworked in one commit (`LearningGoalResource.java` to `CompetencyResource.java`, 56 percent), and it
  differs from what `git log --follow` shows.
- Count a rename that changed nothing: it keeps the three hotspots of Hadoop that only a move made.
- Name the earlier paths in every hotspot of a renamed file: 39 of the 40 written hotspots of Artemis at
  head would carry the sentence, and for 31 of them the count is the same with and without the earlier
  path.
- Say in the texts that a moved file counts twice for the limit, instead of counting it once: the texts
  would carry a rule that no reader of `git show` expects.
