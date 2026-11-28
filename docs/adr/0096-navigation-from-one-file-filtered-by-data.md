# 0096. Navigation from one file, filtered by data

## Status
Accepted

## Date
2026-11-28

## Context
Views are added by several people while the analysis grows. A link to a view without data leads to an empty page. A repo that was analysed without a detector should not show its link.

## Decision
`dashboard/src/lib/nav.ts` is the only place that lists the views of a repo with their path and the note kinds they need. `navFor` returns a link only when the manifest counts at least one note of a needed kind. "Runs and cost" is always shown. The start page `/[repo]` is always shown too: it is labelled "Briefing" when a briefing exists and "Overview" until then, so a repo is reachable before the briefing thinker has run.

## Consequences
- Adding a view is one line in `nav.ts` plus a route folder.
- A link can appear before its page exists. Until then it leads to the not-found page.
- A link that stands for one kind shows the number of its notes, taken from the manifest.

## Alternatives rejected
- Links written in the layout: the list and the data rules would spread over files.
- Always show every link: produces empty views in the demo.
