# 0195. Topics need no decision

## Status

Accepted. Deviates from the catalogue of the concept, like 0016.

## Date

2026-11-28

## Context

The catalogue lists `judgment` and `adr` as the inputs of topic.cluster. A thinker starts only when every
required input has a note. Hadoop has no decision file, and its history shows no window with a large
restructuring, so adr.retro derives nothing. The real run on Hadoop then wrote 10 judgments and no topic,
and the Topics page was empty.

## Decision

`adr` is an optional input of topic.cluster. With at least two judgments the thinker runs. Decisions join
the pack when there are some.

## Consequences

Every repository with judgments has topics. When a decision appears later, the pack changes and the
thinker asks again.

## Alternatives rejected

Writing a placeholder decision for a repository without one: a note that states nothing.
