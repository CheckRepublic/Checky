# 0194. Group author keys with the same name

## Status

Accepted. Refines 0040.

## Date

2026-11-28

## Context

A contributor can use more than one e-mail address. Git's mailmap resolves known aliases.
The remaining hashes can split the same person's changes and lower their share of a file.

## Decision

Find the name used most often for each hash in the window. Group hashes with the same
nonblank name before counting authors and ownership shares. Use the lowest hash in each group
as its key. Keep separate hashes when their names are blank.

## Consequences

The notes keep the same author fields. Distinct contributors with the same name can count as
one author.

## Alternatives rejected

Using Git's mailmap alone. Some repositories do not have a mailmap or list every alias.
