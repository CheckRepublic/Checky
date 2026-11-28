# 0313. Switched-off tests are one finding per module, dated by the commit that switched them off

## Status

Accepted. Builds on 0044 and 0221.

## Date

2026-11-28

## Context

A test that is switched off still looks like coverage and checks nothing. A measurement on Artemis, Kafka and
Hadoop (history since 2023) asked which signs of a weakened test can be read reliably. Removed tests, removed
assertions and changed expected values mostly follow a change of the production code. "This test is switched
off" was right in 30 of 30 cases read by hand. The same measurement followed the tests that were off for twelve
months or more at the cutoff: of 128, none was enabled again in the 21 months after it, 104 were still off and
24 were deleted. Which tests are off, and since when, is a statement about one snapshot and needs no judgement
about a change.

Two things stood in the way of a plain count.

- The date. `git blame` on the marker line names the last commit that changed the line. Hadoop moved from
  JUnit 4 to JUnit 5 in 2025 and turned every `@Ignore` into `@Disabled`. At its head, blame names another commit
  than the one that switched the test off for 50 of 53 markers. `git blame -w`, `-M` and `-C` changed the answer
  for none of 367 markers at six snapshots.
- What a marker means. Of the 118 markers in the Java test files of Hadoop at head, 45 stand on an override that
  takes an inherited test out for one subclass ("the wrapped stream cannot seek"), 16 on a test without a
  statement, 2 on a helper method and 2 on a base class whose tests run in its subclasses. A second reader
  labelled the tests that are off at the head of Hadoop by hand: 42 of 114 are left behind. With the
  overrides, the tests without a statement and the base classes left out it is 42 of 59, and none of the 42
  is lost.

## Decision

- A deterministic thinker `detector.disabled` (detector `disabled_tests`, category `testing`) reads the test
  files of every key snapshot from the `repo.snapshot` note: role `test` and a configured language. A file
  without a marker word is not parsed. The others are parsed with tree-sitter in the thinker itself.
- What counts in Java: `@Disabled` or `@Ignore` on a test method (one test), or on a class (the test methods
  inside without a marker of their own, and one when the file holds none). A test method carries `@Test`,
  another annotation whose name ends in `Test`, `@TestFactory` or `@TestTemplate`. A method with the marker and
  without such an annotation counts when nothing in the file calls it: its `@Test` gave way to the marker. A
  method that sets up or cleans up (`@BeforeEach`, `@AfterAll` and their kin) does not count.
- What counts in TypeScript: `it.skip`, `test.skip`, `xit` and `xtest` with a title and a body, also as
  `.skip.each(table)(title, body)`, and `describe.skip`, `xdescribe` and the Playwright group
  `test.describe.skip` with the tests inside. JavaScript files are not read: `parse.treesitter`, whose table of
  grammars the thinker uses, has none for them, and none of the three repositories configures JavaScript.
- Not counted, because the test runs under a condition: `assumeTrue` and the other assumptions,
  `@EnabledIf...`, `@DisabledIf...`, `@DisabledOnOs` and their kin, `@Tag`, a quarantine such as `@Flaky`,
  `it.skipIf`, `test.skip(condition, reason)` and `test.skip()` inside a test. `test.fixme`, `it.todo` and a
  marker inside a comment do not count either.
- Not counted, because it is switched off by design (Java): a method with `@Override`, a test without a
  statement in its body, a helper the file calls, and a class that another test file extends.
- Since when: blame names a commit for the marker line. When the test of that name carries a marker in the
  version before that commit too, the commit only rewrote the marker, and the search goes on from that version
  (`GitRepo.blame` gives the parent commit and the path there, so renames are followed). A test is found again
  by its name and the nested classes around it. The finding states the author date (the day in UTC) and the
  hash of the first commit before which the test was not switched off.
- The date is a lower bound, written "at least since", in three cases: the history of the clone is cut at that
  commit (a shallow clone); the commit changed more than `cochange_max_files` files and has no earlier version
  of the file, which is how a file looks that such a commit moved without a trace; or the marker line did not
  belong to this test in the commit blame names. That happens when a commit deletes a switched-off test and
  leaves its marker to the next one without touching the line. The date is then that of the newest commit
  known to find the test switched off.
- The text next to the marker goes into the finding. It is the text in the annotation. Without one it is what
  the line and block comments say that stand right above the test or between its annotations and its name (in
  TypeScript: right above the call). Without these it is the paragraphs of a Javadoc block right above that
  speak of the switch (a word that starts with disabl, ignor, skip or enabl). The finding calls it a text and
  not a reason: "TODO: enable or remove the test" is a text too, and the detector cannot tell the two apart.
- One finding per module, key `disabled_tests:<module>`. The title states the number of tests and the oldest
  date, the measures count tests, markers, test files and tests without a text next to the marker. Locations
  are the ten oldest markers, each from the marker line, or from a comment above it, to the line that names
  the test. Its role states the date, the short hash of the commit and the text. `details.tests` lists up to
  200 markers, the oldest first. The candidate carries an `action` written from its measures, no model.
- Test files outside every module share one finding with the key `disabled_tests:(no module)`. Its first
  subject is a file.
- Ranking follows 0044 without a change to `rank.score`. The module is the first subject, so reach and
  activity are `module.fan_in` and `module.churn_12m` of the module the tests belong to. A module that holds
  only tests has no row in these tables, and neither have the files outside every module: both factors are
  then the missing value 0.5 and the finding says so.
- Severity 0.3, the lowest named value and equal to the default. Every marker is a choice somebody wrote into
  the code, while a hotspot or a duplicate (0.4 and more) is something nobody decided. And the score does not
  know how many tests are off: a module with one such test gets the score of a module with 66.
- The fingerprint holds the cap, `cochange_max_files` and the commits where the history of the clone starts,
  because the dates come from the clone and not from a note.
- The dashboard calls one such finding a "disabled test group", which fits a module and the files outside
  every module alike. The key figures are the tests, the test files and the tests without a text. A date that
  is a lower bound shows as "at least" next to the oldest date.

## Consequences

Measured on copies of the baseline boards, without models. Tests switched off and findings:

| | at `t0` (2025-02-28) | at `head` (2026-11-27) | ranks at `head` |
|---|---|---|---|
| Artemis | 2 tests, 1 finding | 100 tests in 15 files, 5 findings | 76, 85, 98, 121 and 123 of 157 |
| Kafka | 8 tests, 4 findings | 5 tests in 3 files, 3 findings | 40, 54 and 56 of 168 |
| Hadoop | 66 tests, 13 findings | 65 tests in 37 files, 14 findings | 68 to 188 of 195 |

- Artemis: 98 of the 100 tests are off since one commit of 2025-03-17 (Remove Gitlab support, 333 files), 66
  of them in the module programming. 58 have a text next to the marker, and for 52 that text is a note to do
  it later ("TODO: enable or remove the test"). At `t0` no Java test was switched off.
- Kafka: one test without a text since 2022-09-20 ("Temporarily disable unsafe downgrade"), two that are
  parked on purpose since 2023, two with a ticket since 2026-09. Three tests that were off since 2023-11 left
  the count one day before the head, when their file was deleted.
- Hadoop: 59 of the 65 tests carry a lower bound: 56 were off at the first commit of the clone (2022-06-01),
  3 came with new files in commits of 66 and 87 files, where the bound is weaker than the truth. 39 have no
  text next to the marker. 28 are off through a marker on 16 classes.
- The text: a first version read the annotation, a line comment behind the marker and one on the line above
  it, and said "no reason stated" otherwise. At the head of Hadoop that was said of 52 tests, and 13 of them
  have their reason in a comment above the first annotation, between the annotations and the name, in a block
  comment, or in the Javadoc of the class. With the reading above 26 of the 65 tests have a text (before 13),
  at `t0` 28 of 66 (before 11). Three markers still stand under a Javadoc block that the finding does not
  quote: it says what the test does and nothing about the switch. Of 11 such blocks at the head of Hadoop one
  speaks of the switch. A text names a ticket for 1 test in Artemis, 2 in Kafka and 4 in Hadoop.
- By marker at `head`: `@Disabled` on a method 100 (Artemis), 5 (Kafka), 37 (Hadoop); on a class 28 tests
  (Hadoop). At `t0` Hadoop still had 39 tests under `@Ignore`. TypeScript: 2 `test.skip` in Artemis at `t0`,
  none at `head`.
- Dates checked by hand on 23 tests against the commit named: 23 right. Plain blame names another commit for
  50 of 53 markers at the head of Hadoop, 6 of 100 in Artemis, none in Kafka. A second check without blame and
  without tree-sitter (the log of the file and a pattern) names the same commit for 158 of 158 markers at the
  three heads. The marker line belonged to another test in the commit blame names for none of the 766 markers
  at the 14 key snapshots, so that lower bound has not been seen outside the tests.
- The day is the one in UTC. `git log` shows the day in the time zone of the author, which is the next day for
  4 of the 158 markers at the heads. The hash next to the date settles it.
- The first 10 ranks stay the same at all 14 key snapshots, so no judgment is asked again on a board with
  models. The first 40 change in Kafka only, where the finding of the module clients enters at rank 32 to 40:
  the decision model sorts one finding more there. Every ranked note below the first new finding gets a new id,
  because its rank is part of it (Artemis: 77 of 152 at `head`). The facts of the day change with the number of
  findings, so the briefing of the day is asked again once, for each of the three comparisons and both roles.
- The ranking gets longer, and "red" is a share of it: in Hadoop the module hadoop-yarn-api turns from amber
  to red without a change in its code, because the top tenth now holds 20 findings instead of 18.
- A run of the thinker takes 0.6 to 4.0 seconds per key snapshot. It runs again for every key snapshot when a
  new head arrives, like `parse.treesitter`, because the snapshot notes share the repo frame.
- A reader of Hadoop will find tests that are off on purpose and stay ("flaky by design", "run by hand"): the
  second reader counted 17 such among the 59 the rules keep. The text shows it, the count does not.
- Not read: Scala tests (Kafka has 5 more `@Disabled` lines there), JavaScript tests, a test that is commented
  out, and a test class kept out of the build by the build file. Not seen: a skipped test whose title is no
  string (`it.skip(name, body)`) and `it.concurrent.skip`.
- Known to go wrong, none of it seen in the three repositories: a method with the marker and without `@Test`
  counts as a helper when its name stands before a bracket a second time in the file, also in a comment. A
  commit that renames a test and rewrites its marker, or moves the marker between the class and its methods,
  ends the search for the date, which is then too young. A comment above a marker is taken as its text also
  when it is a headline for the methods below.
- The score does not know what makes such a finding matter: the number of tests, their age, whether a text
  names a ticket. One more test switched off in a module that has a finding changes no key, so the facts of
  the day do not name it. A count of the tests switched off since the previous snapshot would be the event a
  team acts on. It is not built.
- The example repository of the tests has no switched-off test. Its commit hashes fix the ids of every note,
  and one test of `answer.agent` depends on the order of these ids. The tests of the thinker add commits to a
  copy, and so does the test of the whole catalogue.

## Alternatives rejected

- The date plain blame gives: wrong for 50 of 53 markers at the head of Hadoop.
- "At least since" for every commit over `cochange_max_files`: the commit blame names is that large for 95 of
  the 100 markers of Artemis, and 92 of them were in fact switched off by it.
- One finding per test file: 37 files in Hadoop alone, close to the cap of 40 per detector, and 15 rows for
  what is one decision in Artemis. One finding per test: hundreds.
- One finding per commit that switched tests off: its key is stable too, but the page and the ranking know
  modules, and a test that was off before the history of the clone starts has no such commit.
- The markers as a part of `code.symbols`: a new version of `parse.treesitter` runs every thinker behind it
  again, and the parser would carry a rule that only this detector reads.
- Counting the overrides and the tests without a statement: 61 more markers in Hadoop that nobody left behind.
- Counting `assumeTrue(false)`: it switches a test off, but whether an assumption always fails is a judgement
  about the code around it.
- A higher severity: with 0.5 the two parked tests of Kafka clients would stand at rank 8.
- A measure "tests without a reason": 52 of the 58 texts in Artemis are a note to do it later, and a reason can
  stand where the detector does not read. "Without a text next to the marker" is what it can count.
- Every Javadoc block above a marker as its text: 10 of the 11 blocks at the head of Hadoop say what the test
  does, and one of them names a ticket that has nothing to do with the switch.
- Walking the commits of the file where the marker line belonged to another test: it would give the exact
  date for a case not seen in 766 markers. The lower bound is true and costs one more parse.
