# 0233. A change that reads like a decision gets a draft without a changepoint

## Status
Accepted. Refines 0064 and 0120. Refined by 0261 (no limit of six, an empty answer is not paid twice), 0262 (triage.change picks the changes, not words of the title) and 0263 (batches, not one call per change).

## Date
2026-11-28

## Context
Drafts existed only where the module graph changed a lot. A replaced library, a migration or a new convention moves no module. Hadoop has no changepoint and so had no draft at all.

## Decision
- `adr.retro` also asks about single changes. A change qualifies when it has a pull request with a text, its title has a word like "migrate", "replace", "introduce", "split" or "convention", it is no revert, it has no label "dependencies", and no changepoint pack uses it.
- Order: three modules or more and twenty files or more first, then most files. The first `adr_max_candidates` (6) are asked, one call each.
- The pack is the change with its pull request and issues. The answer holds at most one entry and may be empty: the model says when a change is no architecture decision.
- `drift.changepoint` is now an optional input, so the thinker runs on a repository without changepoints.

## Consequences
- Up to six more calls per repository.
- An empty answer leaves no note. When the thinker runs again with other inputs, such a change is asked again. The same holds for a changepoint whose every draft is left out because a human reviewed a decision with that id (0234). This is the one case where the same input is paid twice.
- A change that leads a reviewed decision takes no place among the six, so a verdict makes room for the next change.
- The title alone picks the changes. A decision whose title has none of the words is still missed.

## Alternatives rejected
- A deterministic thinker of its own with a kind for candidates: one more kind, export rule and catalogue row for a list the drafts already show. Worth it when the candidates need a view.
- Read the changed build files from `git.commit`: closer to a library choice, and thousands of notes more as input. The title words find the same pull requests in the three repositories.
