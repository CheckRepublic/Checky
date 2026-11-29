# 0337. The work per month, AI markers per tool and the bug backlog get their own facts note

## Status

Accepted. Builds on 0137, 0314 and 0326.

## Date

2026-11-29

## Context

New views of the dashboard show the work of the whole history month by month: what kind of work was merged,
how many merged changes carry a visible AI marker and of which tool, and how the bug backlog grew and shrank.
The dashboard reads only the export, and the export holds a change, an issue and an AI marker only when another
note points to it (0137, 0326). A view cannot count merges, markers or issues per month from that.

`insights.facts` (0326) counts merges, but per comparison and for a window. A new field there, or in
`news.facts`, gives a facts note a new id and asks the model of the briefing again. A field there that is the
same for every comparison is also stored once per comparison.

## Decision

- A new thinker `work.facts` (deterministic, repo frame, stage 5, no model) writes one note of the new kind
  `work.facts` for the repository, over every merged change on the board. It reads `change`, and when they are
  on the board `change.ai_signal` and `github.issue`. The kind is exported whole. No existing thinker, kind or
  model input changes.
- `months` is every UTC month from the first to the newest merged change, without gaps. The month of a change is
  the month of its `merged_at`.
- `mix` states per month the merged changes, the bug fixes and the count of every kind.
  - When at least half of the merged changes have a title that starts with one to four words of letters and a
    colon ("Development: ...", "`Programming exercises`: ..."), a kind is that prefix. Back-ticks are dropped and
    the case is folded. A ticket key such as `KAFKA-1234:` has digits and is no prefix.
  - Else, when at least half carry a label, the kind of a change is the one of its labels that most merged
    changes carry, so each change has exactly one kind and the counts of a month add up to its changes.
  - Else no kind is read and every change is "other".
  - The six most frequent kinds are named, everything else is "other", always last. Six series are what a
    stacked chart still tells apart.
  - A merged change is a bug fix when one of its labels is `bug` or `bugfix` (any case), or when it names an issue
    with the label `bug`. Without such a label on any change and without any issue note, bugs are not measured
    and every month states null, not zero.
- `ai` is null without any `change.ai_signal` note. Else it states per month the merged changes with a visible
  marker and the merged changes of the month. A marker joins its change by `pr:<number>` or by
  `commit:<sha12>` of one of its commits. A change counts once, under the tool of its first marker. A marker
  without a merged change is not counted. A marker is a lower bound: most use of AI tools leaves none.
- `bugs` is null without any `github.issue` note. Else it states the issues with the label `bug`, the ones open
  now, and per month the bugs opened, closed and open at the end of the month, and the median days from opened
  to closed of the bugs closed in the month. With fewer than five closed bugs the median is null, because it
  would move with one issue.
- Privacy (0314): the note holds counts only. No name, login, key or hash of a person.
- The note names few sources on purpose (the newest merged change, the newest counted marker, the newest bug
  issue): every source is exported, and the counts rest on every change of the board.

## Consequences

- An export written before the thinker ran has no such note, and a page then draws none of these views. A
  repository without issue notes (Kafka) has `bugs` null, one without markers has `ai` null, and a page leaves
  those parts out.
- On Artemis the run takes under a second: 6,302 merged changes in 47 months, 6,290 of them with a title prefix,
  126 changes with a marker, 1,372 bugs of which 18 are open.
- "Programming exercise" and "Programming exercises" are two kinds: the thinker reads titles as written and does
  not guess that two prefixes mean the same.
- A change with no prefix counts as "other". On a repository that reads kinds by label, labels such as
  "ready to merge" can become kinds; the rule sentence in the note says how the kinds were read.
- An issue closed at an unknown time is left out of the backlog per month, but counts in `total`.
