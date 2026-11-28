# 0202. Link changes to default branch history and merge CI

## Status

Accepted. Refines 0060.

## Date

2026-11-28

## Context

A merge into a feature branch could claim default branch commits. CI on a cached merge commit could be missed. A new module mapping could leave old change notes current.

## Decision

Expand a cached merge's second-parent range only when the merge is reachable from the default ref. For a nested merge, find the first commit on the default branch's first-parent line that contains it. Exclude commits already reachable from that commit's first parent. Count CI on the union of the constituent commits and the cached merge commit. Include the default ref's head and the ordered module patterns in the run fingerprint.

## Consequences

Default branch commits keep their original changes when a feature branch syncs. A nested pull request can still own commits that arrive with its enclosing merge. Each change uses the current module mapping. CI on a merge commit counts once even when the commit is also a constituent.

## Alternatives rejected

Using every cached merge can attribute a default branch commit to an unrelated pull request. Counting only constituent commits misses runs on two-parent merges.
