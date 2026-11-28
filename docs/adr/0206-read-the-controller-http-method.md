# 0206. Read the controller's HTTP method restriction

## Status

Accepted.

## Date

2026-11-28

## Context

A Spring handler can use a path-only request mapping in a controller that restricts the HTTP method.

## Decision

Use the class-level method restriction when a handler's request mapping supplies no method.

## Consequences

A change to the class-level method can remove one endpoint and add another at the same path.

## Alternatives rejected

Using ANY for every handler with a path-only mapping hides changes to the controller's restriction.
