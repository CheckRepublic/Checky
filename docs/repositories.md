# Add a repository

Write `config/repos/<name>.yaml`. `config/repos/hadoop.yaml` is the shortest example. The fields:

- `name`, `path` (may use `${CHECKY_REPOS}`), `github` (`owner/name`), `default_ref`, `history_since`, `cutoff`
- `snapshots`: labels with `before: <date>`, `commit: <sha>`, `ref: <ref>` or `days_before_head: <N>`.
  `compare`: the pairs to compare. `quarterly_since` adds a light snapshot at every quarter start, for charts
  over time
- `days_before_head: N` is the last commit before 00:00 UTC of the day of the head commit minus N days. 0 is
  the day before the head (label `prev`), 30 is a month back (label `d30`). `daily_light: 13` adds one light
  snapshot per day before `prev`, with the date as its label. These snapshots move with the head. They are
  compared only through `compare`, so add `[d30, head]` and `[prev, head]` after the first pair
  ([ADR 0251](adr/0251-relative-snapshots-are-counted-back-from-the-day-of-the-head-commit.md))
- `languages` (`java`, `typescript`, `go`, `php`), `source_roots`, `test_patterns`, `generated`, `exclude`
- `modules`: path patterns, first match wins. `{module}` takes one path segment
- optional: `rules` (architecture rules the repository states), `questions` (saved questions), `sarif`
  (scanner result files), `ranking` (other numbers than `config/ranking.yaml`), `limits`, `demo_upstream`
  (the repository a demo steps through, as in `config/repos/artemis-demo.yaml`)

Then clone it to `$CHECKY_REPOS/<name>`, run `checky fetch <name>` and `checky run <name>`.
