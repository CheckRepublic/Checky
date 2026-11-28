# 0193. Keep TypeScript regex literals whole

## Status

Accepted. Refines 0042.

## Date

2026-11-28

## Context

Tokenizing the contents of a TypeScript regex removed its spaces. Patterns that match different
strings then appeared identical to the duplicate detector.

## Decision

At a slash in a TypeScript expression-start position, read a regex literal as one token with
its original text. Use the preceding tokens to distinguish these positions from division.

## Consequences

Spaces, escapes and flags stay in the token. A division chain still has separate operator and
operand tokens. The tokenizer uses local context and does not parse the whole file.

## Alternatives rejected

Treating all text between slashes as a regex. It would turn ordinary division into a literal.
