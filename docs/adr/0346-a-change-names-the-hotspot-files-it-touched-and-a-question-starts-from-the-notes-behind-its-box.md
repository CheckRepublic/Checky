# 0346 A change names the hotspot files it touched, and a question starts from the notes behind its box

Status: accepted
Date: 2026-11-29

## Context

A reader asked on the box "Look first" of the briefing: "Which other hotspot files did #14808 touch?" The
box itself says that the pull request touched 22 of the 40 hotspot files. The board answered that no note
records this, and added a table of all 40 hotspot findings. Three causes:

- No exported note holds the files of a change. news.facts finds the hotspot files a change touched and
  keeps one sentence with the first three names ("... and 19 more").
- answer.agent finds its candidates by a search over summaries. The facts note behind the box says "294
  merged changes" and matches no word of the question, so the model never saw it. The notes of one pull
  request rank below every note that shares a word with the question.
- The prompt asked for one Text block when the candidates do not answer. The model added a table beside
  the point.

## Decision

- A new thinker `change.hotspots` writes one note per merged change of the last twelve months that touched
  a file of a ranked hotspot finding at the newest key snapshot. Its `files` list holds the name, module,
  rank and score of each such file and the id of its finding. It is deterministic and in the repo frame.
- A question about a box carries the notes the box names (`data-checky-sources`, 0324) in a section of its
  context, "Notes behind the box". answer.agent takes these notes as its first candidates.
- A pull request number in the question or in the box ("#14808") adds what the board holds about that pull
  request as candidates: `change.hotspots`, `change`, `change.review`, `github.pull_request`.
- The prompt says: a question about one thing shows only what is about that thing, and a view that cannot
  answer is one Text block and nothing else.

## Consequences

- "Which hotspot files did this pull request touch?" gets a table of exactly these files (0345: `rows`).
- 583 notes for Artemis, 0.8 seconds to write. news.facts and the briefing are not changed.
- The version of answer.agent is 1.5.0: a kept answer is built again when its question is asked again.
- The ids of the notes behind a box take a few hundred of the 4000 characters of the context.

## Alternatives rejected

- Store the full list in news.facts. Its entries are lists inside lists, which a block cannot draw as rows,
  and every thinker that reads news.facts would run again.
- A new option of `checky ask` for the sources. The context already carries the box and the chat in
  sections with a fixed first line, so one more section needs no change of the command or of the kind.
