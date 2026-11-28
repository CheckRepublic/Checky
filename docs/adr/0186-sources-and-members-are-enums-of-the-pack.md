# 0186. Sources and members are enums of the pack

## Status

Accepted. Refines 0122 and 0123.

## Date

2026-11-28

## Context

adr.retro and topic.cluster asked for note ids as free strings and refused an answer that cited a note
outside the pack afterwards. The pull request numbers a draft may cite were not named in the request.

## Decision

- The answer schema of each call lists the ids of that call's pack as the only values of `sources`
  (adr.retro) and `members` (topic.cluster), with at least one item. Structured output then cannot name another note.
- adr.retro lists the pull request numbers (`pull_requests`) and the issue numbers (`issues`) of its pack in
  the request, and asks for "PR #123" and "issue #123".
- Before emitting, both run the check of the gate (`check_references`, 0180; also 0181 for topics and 0200 for drafts) and ask once
  more with the reason when it fails. A second failure is recorded with `ctx.reject`. A refused call costs only
  its own changepoint or snapshot.
- The thinkers still check membership themselves, because a gateway without structured output (fake, proxy)
  does not enforce the enum.

## Consequences

A schema differs per call, so the schema cache of the API does not help across calls. The packs are small.

## Alternatives rejected

A fixed schema with a check afterwards: a refused answer is a paid call for nothing.
