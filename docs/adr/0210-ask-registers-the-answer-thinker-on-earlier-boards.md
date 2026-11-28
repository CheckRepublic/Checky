# 0210. Ask registers the answer thinker on earlier boards

## Status

Accepted. Refines 0089 and 0160.

## Date

2026-11-28

## Context

An analysis from an earlier build can have a list of current thinkers without the answer thinker.
Ask writes a question and builds an answer, but the board does not return that answer or its
relations.

## Decision

When ask uses the frames of a completed analysis, add the answer thinker to its recorded list if it
is absent. Keep the order and entries of the list and all recorded frames.

## Consequences

Ask can answer from a stage-three analysis with this list. The answer and its relations are current.

## Alternatives rejected

Require another analysis before writing the question. The recorded analysis already has the evidence
ask needs.
