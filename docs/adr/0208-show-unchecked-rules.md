# 0208. Read binding decisions and show completed rule checks

## Status

Accepted. Refines 0185.

## Date

2026-11-28

## Context

Later words in a status note could override the stated status. A rule without a binding decision may have no check and no ranked findings. The decisions page printed zero, the same value as a completed check with no violations.

## Decision

Read only the leading status word after markup, including after a Markdown task marker. In an export that supports rule.check, show “not checked” when the check is absent. Use the ranking fallback for legacy exports. Use a separate sentence for a single rule with zero violations.

## Consequences

An accepted decision stays in force when its status says it supersedes another decision. A checked zero remains visible. A total that covers only some rules has a lower bound.

## Alternatives rejected

Reading the whole status lets later comments override it. Using the ranking whenever a check is missing makes an absent check look complete.
