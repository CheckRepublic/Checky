# 0180. The write gate checks references by type

## Status

Accepted. Refined by 0199. Refines 0013 and 0082.

## Date

2026-11-28

## Context

The gate searched every pull request number, commit hash and back-ticked name of a model text in the
flattened text of all pack notes. So a pack with pull request 13013 and the title "Fix issue #42" let a
draft say "introduced in PR #42". In the same way the body of a pull request could vouch for a commit or a
class name that no code of the pack shows.

## Decision

- `check_references(texts, pack)` builds what the pack can vouch for (`pack_refs`):
  - pull requests: numbers of `github.pull_request` notes, `pr_number` of changes and commits, subjects of type pr;
  - issues: numbers of `github.issue` notes, `issue_numbers` of changes, subjects of type issue;
  - commits: shas of `git.commit` notes, the commits of changes and their `commit:` ids, locators, subjects of
    type commit, and the payload fields that hold a commit as data (`sha`, `commit`, `commits`, `from_commit`,
    `to_commit`, `commit_from`, `head_sha`, `merge_commit_sha`). A short hash matches the start of a known one,
    and a full hash matches a stored short one;
  - names: the text of the notes (summary, payload, subject, locator) without the free text people wrote
    about a change: `body` of pull requests, issues and commits, `trailers` of commits, `intent` of changes.
- "PR #12", "PR 12" and "pull request #12" must be a pull request of the pack. "#12" and "issue #12" may be a
  pull request or an issue of the pack. A number that stands only in a title is neither.
- The gate keeps the check that every cited id is in the pack and every quote stands in the cited note.
- `check_model_text` (the check on flattened text) stays for callers that only have a text.
  `views.check_text` uses the typed check.

## Consequences

A model can no longer turn an issue into a pull request or borrow a name from a pull request body.
Model thinkers that check before they emit, so they can ask again, use `check_references`: adr.retro and
topic.cluster call it directly, and judge.finding through `model_support.gate_problem`, so a retry names the
reason the gate refuses with.

## Alternatives rejected

Leaving out every PR text from the search: a title that names a decision would no longer count.
