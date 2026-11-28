# 0027. An example repository with a fixed history as test fixture

## Status
Accepted

## Date
2026-11-28

## Context
Tests must not depend on the large analysed repositories. They need known problems to find, and the same commit hashes on every run.

## Decision
- `tests/fixtures/build_fixture.py` builds the repository `shop`, in Java and TypeScript. Authors and dates are fixed, so commit hashes are stable.
- A test checks that a second build gives the same hash.
- Planted on purpose: a module cycle that closes after the cutoff, rule violations, a hotspot and knowledge island, hidden coupling, duplicates, access in the same package and by wildcard, a TypeScript alias, a test for one service only, HTTP endpoints (one added after the cutoff), a documented ADR, commits with a co-author trailer, PR numbers in subjects.
- The fixture also writes a GitHub cache with pull requests, an issue, CI runs and releases.
- `tests/conftest.py` offers `shop_board`: one full run of all thinkers with the fake model gateway.

## Consequences
- Each thinker is tested against known facts. Thresholds in the fixture config are lower than the defaults.
- A double run on two empty boards can compare top findings.

## Alternatives rejected
None named in the build plan.
