# 0218. Serialize publication per repository

## Status

Accepted. Extends 0160.

## Date

2026-11-28

## Context

Commands with different board files can write the same repository export at the same time. They
share its staging folder.

## Decision

Take an export lock for the resolved results directory and repository name before using the staging
folder. Hold it through the folder swap and index update. Keep the board and shared index locks.

## Consequences

Two writers for the same repository and destination wait for each other. Exports for other
repositories can still prepare their folders at the same time.

## Alternatives rejected

Keep only the board lock. Different board files have different locks. Take the shared index lock for
the whole export. That would make different repositories wait too.
