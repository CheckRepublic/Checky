# 0330. The page of a topic opens with Checky's explanation, then figures, charts and links

## Status

Accepted. Builds on 0324 and 0325.

## Date

2026-11-29

## Context

"Understand" on the briefing opens the page of a topic. That page showed the chart of the row again and a list,
and the page of "Look first" showed four bars and three lines. A reader who clicked to understand a topic did
not get an explanation, and the export holds far more about a change than the page showed.

## Decision

- The page of a topic and the page of "Look first" open with a panel "Checky explains". It shows the sentence
  of the briefing at once. Then the dashboard asks `checky explain` in the new mode `page`: the model gets the
  page text and the notes behind it and answers in five to seven sentences (what happened, how far it reaches,
  what the change is about, what stands out, where to look first). Without a model the answer is built from
  the same sources. The sources of the answer stand under it as links.
- The mode `page` uses the prompt of the deeper answer (0324) with its rules; only the length differs. The
  answer is cached on the server like every other line.
- Under the explanation stands a row of key figures, then the charts, then the lists, each item with its link
  to GitHub and to its note.
- The page of "Look first" reads every note about the pull request (`changeDetail`): lines added and removed,
  approvals and comments, the time from opening to the merge, the check runs, the added lines per module and
  per file with links to the code at the merge commit, the description of the pull request, and the decisions
  that were read out of it. No name of a person is shown.
- The added lines per module and per file come from the review note. It counts production files in at most 300
  files of a commit; the panels say so.

## Consequences

- One model call per topic, period and role on the first view (about 0.013 USD and 4 s on Opus, measured once),
  then the cache answers.
- The export holds a part of the notes only. A panel whose note is missing is left out.
