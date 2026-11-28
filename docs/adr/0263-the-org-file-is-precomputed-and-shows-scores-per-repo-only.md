# 0263. The org file is precomputed and shows scores per repo only

## Status

Accepted. Extends 0137 and 0241.

## Date

2026-11-28

## Context

The org pages of the dashboard show every member at once: findings, lines of code, trend, drift, cost and the
links of 0262. The dashboard could read the exports of all members on each request, but an org of fifty repos
means fifty manifests and their notes per page, a stamp per repo for the live reload, and a page that may read
one member in the middle of the swap of its export.

The score of a finding is a percentile and a threshold within its own repo, and a repo file may override the
ranking weights. A score of 0.6 in one repo and 0.6 in another do not say the same.

## Decision

- `checky.orgexport.export_org` writes one file, `results/_orgs/<org>.json`, from the boards of the members. It
  opens each board read-only under that board's lock, one at a time, so it never holds two board locks.
- What a member contributes follows the views of one repo, so the org page and the repo pages agree: the
  findings of the head snapshot as `getFindings` joins them, the metrics of `repoTrend`, the drift totals of
  the manifest for the pair that ends at head, and everything spent on the board as the manifest's `usage`.
- A member that failed in this run, or has no board, has its status, its error and no numbers, even when its
  board holds an earlier analysis. The page shows that it is missing instead of numbers of an unknown age.
- `content_hash` is the SHA-256 of the file without `generated_at` and `content_hash`. The file is written to a
  partial file and renamed, and only when the hash changed, under `org_export_lock`. `results/index.json` gains
  `"orgs"`, written under the existing `.index.lock`. A repo export keeps that list, and an org export keeps
  `"repos"`.
- `org run` writes the org file after the members, also when some failed. It exports a member only when a run
  changed its board or the member has no export yet, so a second run of an unchanged org changes no file. `watch` writes the org file after a
  round in which a member was exported or failed, failed in the round before, joined or left, or when the file
  is missing. `checky org export <org>` writes it from the boards and runs nothing.
- Scores are never compared across repos. The org list of findings takes every repo's #1, then every #2, ties
  by repo name, shows "#1 in shop" and "Score within its repository", and never an org rank.
  `ranking_overridden` says when a repo file changes the weights. `at_cap` names the detectors whose count is a
  lower bound (0224).

## Consequences

- An org page reads one file, has one stamp, and stays whole while a member's export is swapped.
- The file holds `source_generated_at` of each member's export, so a page can say that a member was exported
  again after the org file was written. `checky run` of one member leaves the org file as it is until the next
  `org run`, `org export` or watch round.
- The org file repeats a few numbers of the member exports. Both are written from the same board, so they
  differ only when one of them is older.
- An org-wide "top 10" does not exist. A reader compares repos by counts per detector and category, not by score.

## Alternatives rejected

- Reading all member exports in the dashboard: many files per page, a stamp per repo, and the selection rules of
  the export a second time in TypeScript.
- Showing the last numbers of a failed member: they would look current next to members of this run.
- One ranking across the org by score: the scores are not on one scale.
- Normalising scores across repos: it would need the findings of all repos in one run of `rank.score` and a
  new meaning of the score that no repo page shows.
