# 0200. Check code citations before writing a draft

## Status

Accepted. Extends 0180 and 0186.

## Date

2026-11-28

## Context

A draft that named a missing file and line in plain text passed the check for references.

## Decision

Check the draft text for code mentions and line spans as well as typed references before emission.

## Consequences

The retry can name the missing path or line. The second answer must pass both checks.

## Alternatives rejected

Checking only back-ticked names misses ordinary prose.
