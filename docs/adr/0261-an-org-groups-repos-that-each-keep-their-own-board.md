# 0261. An org groups repos that each keep their own board

## Status

Accepted.

## Date

2026-11-28

## Context

Checky analyses each repository on its own: one file in `config/repos`, one clone, one board, one export, one
section of the dashboard. A company with fifty services had to write fifty repo files, run them one by one and
compare them by hand. Nothing said which repos belong together.

Most repos of one org share their layout and their languages, so their repo files differ only in name, path
and GitHub name. Many of these repos are not known in advance: they appear on GitHub and should be analysed
without a file each.

## Decision

- A new file kind `config/orgs/<org>.yaml`, read by `load_org` with the same name-or-path rule as `load_repo`.
  It lists its repos in three ways: the name of a repo file (read as it is, the org changes nothing in it), an
  inline entry merged over the `defaults` of the org, and the repos found on GitHub under `discover`.
- `defaults` is a partial repo file. It cannot set `name`, `github` or `path`, which are per repo. An inline or
  discovered member without snapshots gets `t0` before the cutoff and `head`. Its `t0` is optional: a repo
  younger than the cutoff is analysed at head only instead of stopping the run.
- `checky org discover` lists the repos of the GitHub login into `$CHECKY_DATA/org-cache/<org>/repos.jsonl`,
  unfiltered. Loading the org file only reads that list and applies `include`, `exclude`, `archived`, `forks`
  and `limit`. A listed repo wins over a discovered one with the same GitHub name, and over a discovered one
  with its name when it has no GitHub name to compare (a repo file such as `kafka.yaml`). The discovered one is
  skipped with a note, before the limit. The same name with another GitHub name is an error, because both
  would share one board.
- The reference a member follows: a discovered repo `origin/<default branch>`, an inline repo with a GitHub
  name `origin/HEAD`, unless the entry or the defaults name one. `HEAD` of a clone made by `git clone` never
  moves on `git fetch`, so under `checky watch` such a repo would stay at the commit it was cloned at.
- When `config/repos/<name>.yaml` does not exist, `load_repo` looks for the name among the members of every
  file in `config/orgs`. `run`, `export`, `status`, `fetch`, `ask`, `watch` and the Ask action of the dashboard
  work for inline and discovered repos without a change.
- `checky org list|discover|run|export <org>`, and `checky watch --org <org>`, repeatable. `org run` runs the
  members one after the other, each in its own `try`, and ends with exit code 1 when a member or one of its thinker runs failed. `watch` reads
  the org file and the discovery list again every round and discovers again every `--discover-interval`.

## Consequences

- Every member is a repo like any other: its board, export and dashboard pages are the same as for a repo file.
  A repo in two orgs has one board and one export.
- A run reads no network to know the members. Two runs between two discoveries analyse the same repos.
- The fallback of `load_repo` skips an org file that cannot be read or resolved, and names it in the error
  for a name it does not find. A broken org file hides only its own members. A repo with a file of its own is
  not affected.
- The repo files of Artemis, Kafka and Hadoop and their commands are unchanged.

## Alternatives rejected

- One board for the whole org: every frame, finding key and subject would need a repo id, and the runner is
  bound to one repo (0262).
- Discovery while loading the org file: every run would need the network and could analyse other repos than
  the last one.
- `HEAD` for inline repos, as for repo files: a watched clone would never follow its remote.
