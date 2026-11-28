# 0209. Mark the modules that left a cycle

## Status

Accepted. Refines 0188.

## Date

2026-11-28

## Context

When a cycle shrank, the graph marked every old member as having left, including the modules still in the cycle.

## Decision

Use the list of modules that left when a cycle shrinks or splits. Mark every old member when the entire cycle disappears.

## Consequences

The graph distinguishes retained members from modules that left.

## Alternatives rejected

Marking the whole old cycle gives the same signal for a shrink and a removal.
