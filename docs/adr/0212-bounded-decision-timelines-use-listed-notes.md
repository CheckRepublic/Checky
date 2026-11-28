# 0212. Bounded decision timelines use listed notes

## Status

Accepted. Extends 0183.

## Date

2026-11-28

## Context

An answer with a scope or a cutoff could show every decision. Its cards could also show violations
measured at head.

## Decision

Require decision IDs for a bounded timeline. Check their scope and date. The dashboard keeps only
matching listed decisions, including when it reads older answers. It omits violation counts and
links in bounded timelines. With a cutoff it also omits the link to the decision file at the current
revision.

## Consequences

A bounded timeline can be empty. If it names a decision in the export, it says that no decision
matches the view. If all the named decisions are missing, it says that the export holds none of
them. The decisions page still shows all current decisions and the violations at head.

## Alternatives rejected

Let an omitted or empty list use all decisions. It would broaden the question. Show head violations
beside every decision. Those violations are outside the bound in some answers.
