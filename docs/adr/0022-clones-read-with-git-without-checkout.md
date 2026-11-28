# 0022. Clones outside the repository, read through git without a checkout

## Status
Accepted

## Date
2026-11-28

## Context
The history is needed, so a shallow clone is not enough. The analysed repositories are large. Analysis must read the same repository at several commits.

## Decision
- The analysed repositories are full clones outside the Checky repository, in `<data dir>/repos/<name>` (the plan uses `checky-task-data/repos/`).
- Checky reads them with Git and never checks out a commit:
  - `git ls-tree -r -l -z <commit>` for the file tree
  - one long-lived `git cat-file --batch` process for file content, addressed by `<commit>:<path>` or blob id
  - `git log --no-merges --numstat` for the history
  - `git rev-list -1 --first-parent --before=<date>` for the last commit before a date
- Symbolic links are skipped.

## Consequences
- Any commit can be read at any time. The working tree is not touched.
- Commit hashes are the stable address of every snapshot.
- Merge commits do not appear in the history.

## Alternatives rejected
None named in the build plan.
