# 0201. Keep reusable answers before asking for new ones

## Status

Accepted. Extends 0151.

## Date

2026-11-28

## Context

A service stop at the first request could hide a valid draft or verdict that ranked below that request.

## Decision

Keep every reusable answer for the selected items before asking about any new item. Write verdicts that need no request in the same pass.

## Consequences

A partial run carries forward its valid answers and their relations, even when the first request fails.

## Alternatives rejected

Keeping each answer in rank order can hide valid answers below the point where a run stops.
