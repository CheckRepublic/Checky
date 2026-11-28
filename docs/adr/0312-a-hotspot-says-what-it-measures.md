# 0312. A hotspot says what it measures: lines, functions and the most complex function

## Status

Accepted. Refines 0031, 0047 and 0246.

## Date

2026-11-28

## Context

A hotspot is a file with many commits and a high `file.complexity`: the number of its functions plus its
decision points (0031). The title said "Hotspot Exercise.java: 30 commits in twelve months, complexity 151", and
a reader takes "complexity 151" for hard code. `Exercise.java` has 108 functions, and the most complex one has
complexity 8.

Measured on Artemis, Kafka and Hadoop at the head commit and at t0 (`~/checky-data/scratch/ideas/size-control`):

- The number follows the lines of the file: correlation 0.90, 0.94 and 0.95 with the non-blank lines.
- It has no effect of its own on later fixes at equal size: partial rank correlation 0.007, 0.022 and -0.028 with
  the fix commits after t0 when the code lines are held fixed. For the lines at equal complexity it is 0.21,
  0.09 and 0.07.
- No measure that is not size does better as the second factor: decision points per 100 lines, the highest
  complexity of one function and the share of the file in complex functions all find fewer later fixes and
  keep fewer of the hotspots that reviewers judged worth acting on.
- The lines alone do as well, but they let constants files and Javadoc files in, which this number keeps out.

So the measure is right as a factor and wrong as a name. 0196 already found a judgment that called the complexity
of a file "concentrated" in a function with complexity 3.

## Decision

- **The measure stays.** `file.hotspot` is the percentile of the commits times the percentile of
  `file.complexity`. The set of hotspot findings, their keys, their scores and their order do not change.
- **One name in every text: functions plus decision points.** The metric names `file.complexity` and
  `module.complexity` and the payload key `complexity` keep their names, because other code and earlier boards
  read them. "Complexity" stays the word for one function: 1 plus the decision points of that function.
- **A hotspot shows what a developer can check in the file.** The title is "Hotspot Exercise.java: 30 commits in
  twelve months, 804 non-blank lines, 108 functions, the most complex has complexity 8". A file with one function
  says "1 function with complexity 20", a file without one "0 functions". The summary adds "with churn at
  percentile 99.5 and functions plus decision points (151) at percentile 99.0 among production files", and for a
  file with syntax errors that its functions and decision points are an estimate.
- **Three more measures** on a hotspot and on a hotspot without a direct test reference, next to the ones that
  exist: `non_blank_lines`, `functions` and `highest_function_complexity` (left out for a file without a
  function). They come from the entry of the file in `code.symbols`. The parser is unchanged.
- **Non-blank lines, said so.** `non_blank_lines` is `file.loc`: every line that is not blank, comments
  included. A developer gets the same number with `git show <commit>:<path> | grep -c '[^[:space:]]'`.
  `wc -l` counts the blank lines too.
- **"The most complex", not "the largest".** The largest function by lines is often another one.
- **A function** is what the parser counts (0031): a method, a constructor, an accessor, a named function, and a
  function assigned to a name. An anonymous callback is no function of its own. Its decision points count for the
  function around it.
- `metric.change` says "functions plus decision points" in its summaries and as the unit of `file.complexity` and
  `module.complexity`. `drift.diff` titles a change of `module.complexity` "Functions plus decision points of
  exam rose from 1200 to 1800". The prompt of `judge.finding` names the size measures of a hotspot and what
  "complexity" counts.
- The dashboard shows commits, non-blank lines, functions and the complexity of the most complex function as the
  figures of a hotspot, lists `complexity` as "functions plus decision points", and labels the two charts that
  way. The zone of the file chart is "Changes often and is large".
- Versions: `detector.change` 1.5.0, `detector.untested` 1.2.0, `metric.change` 1.1.0, `drift.diff` 1.3.0,
  `judge.finding` 1.4.0.

## Consequences

Measured against a run of main without a model (`boards-base4`), every snapshot of the three boards:

- The same finding keys with the same rank, score and factors: 982 of 982 ranked findings on Artemis, 639 of 639
  on Kafka, 720 of 720 on Hadoop. The 560 hotspot candidates keep their keys, their order, their locations and
  every measure they had.
- A title is longer: at head the median goes from 84 to 140 characters on Artemis, from 76 to 132 on Kafka and
  from 71.5 to 127.5 on Hadoop. The longest has 165.
- The 120 hotspots at the three head commits, counted again on the files: `non_blank_lines` is what
  `grep -c '[^[:space:]]'` counts in 120 of 120, and what `wc -l` counts in none. The number of functions and the
  highest complexity of a function are what javac (91 Java files) and the TypeScript compiler (29 files) count
  in 120 of 120. The sum differs once, by 1, in the one file whose summary says that the parser reported syntax
  errors. The largest function by lines is not a most complex one in 56 of the 120.
- 9 of the 120 hotspots have no function of complexity 10 or more. The title now shows that:
  "UserRepository.java: 36 commits in twelve months, 1725 non-blank lines, 146 functions, the most complex has
  complexity 3" was "complexity 165".
- A text that states these numbers passes the checks of model text (0245), and a test covers it: the write gate,
  the number check of `briefing.today` and the counted things of a view text. "506 non-blank lines" and "506
  lines" pass, "506 functions" is refused.

What it costs on a board with models, once:

- Every hotspot and every hotspot without a test gets a new note id: 294 candidates on Artemis, 160 on Kafka, 186
  on Hadoop, over all snapshots with findings. `triage.finding` asks again for those among the first 40 at the
  model snapshots: 17, 23 and 29 at head.
- `judge.finding` has a new version, so it asks again for all of its first ten findings. 5, 7 and 10 of them are
  hotspots and would be asked again in any case.
- `classify.drift` asks again for the drift items on `module.complexity`: 42 on Artemis, 13 on Kafka, 2 on
  Hadoop. All of the 1,698, 1,080 and 2,054 changed `metric.value` notes come from `metric.change`.
- On Hadoop two of three `news.facts` notes name a hotspot without a test by its note id, which is new, so
  `briefing.today` writes those two comparisons again.

Known limits:

- Comments count as lines. `FileSystem.java` of Hadoop has 4,644 non-blank lines, and 2,464 of them start as a
  comment.
- In TypeScript the 29 hotspots of Artemis hold 1,404 functions and 1,387 anonymous callbacks that are not
  counted as functions. 304 of their 4,179 decision points sit outside every function, most of them in
  `computed(...)` signals of a field. They count in the sum and in no function, so "the most complex has
  complexity 21" can understate a component that keeps its logic in signals.
- The parser counts a Java method as a function. "108 methods" in a model text is refused for "108 functions"
  by the check of counted things (0245), and the model is asked once more with the reason.
- The sample export of the dashboard keeps its made-up texts. `pnpm sample` does not write the committed sample
  again as it is, so it was left alone.

## Alternatives rejected

- Lines as the second factor: at t0 20 of the 120 hotspots change and the later fixes they find stay the same
  (+7, -11 and +1 fix commits). At head constants files and Javadoc files enter (`DFSConfigKeys.java`,
  `YarnConfiguration.java`, `KafkaConsumer.java`).
- Decision points per 100 lines, the highest complexity of one function, or the share of the file in complex
  functions as the second factor: each finds fewer later fixes and loses hotspots that reviewers judged worth
  acting on.
- New names for the metrics and the payload key: every reader of `file.complexity` and of `measures.complexity`
  would change, and a board written before would not match.
- "804 lines": a developer who runs `wc -l` gets 960.
- "The largest has complexity 8": it reads as the longest function, which is another one in 56 of 120 hotspots.
- No change to the prompt of `judge.finding`: the model reads the key `complexity` and would go on calling the
  sum the complexity of the file.
