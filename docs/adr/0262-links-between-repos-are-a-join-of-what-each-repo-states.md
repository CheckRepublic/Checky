# 0262. Links between repos are a join of what each repo states

## Status

Accepted. Applies 0032 to imports across repos.

## Date

2026-11-28

## Context

An org view should say which repo uses which. `resolve.imports` already calls an import external when no
type and no package of the repo matches it, but it only counts these imports, and keeps them in the
`code.symbols` attachment, which is not exported. Nothing stated what a repo offers to others.

Two places could hold the links: a board of the org, or a step that reads the boards of the members.

## Decision

- A new deterministic thinker `boundary.scan` (stage 1, one run per snapshot) writes the kind `code.boundary`.
  Its attachment states what the repo provides (Java packages with their top-level types in production code,
  the names of its `package.json` files, the Maven coordinates of its `pom.xml` files) and what it requires
  (external Java packages and npm names with counts and file and line samples, the first five and the first
  of every type beyond them, and the declared Maven and npm dependencies). It uses the resolver setup of
  `resolve.imports`, so both agree on what is external. `resolve.imports` keeps its version, so an existing
  board gains one run and reruns nothing.
- `checky.orglinks.link_repos` joins the boundary notes of the head snapshots of the members. It is pure:
  dicts in, sorted dicts out. Edge kinds are `java_import`, `npm_import`, `maven_dependency` and
  `npm_dependency`, one edge per consumer, provider and kind.
- Never guessed (0032): when several repos provide a package or a name and the type does not decide, the
  references are counted as `ambiguous` and no edge is drawn. A private `package.json` provides nothing.
- An edge keeps the ids of both boundary notes, both commits and up to five samples, so a view links to the
  note in each repo and to the line on GitHub.
- There is no org board and no board shared by the members. The join runs in the org export (0263).

## Consequences

- A board analysed before this change has no boundary note until its next run. Until then the repo has no links.
  The org export still shows its numbers.
- Links describe the head of each repo. The heads of two repos are of different dates, so there is no drift of
  links over time.
- The join takes milliseconds and needs no model call and no run history, so it is computed again on every org
  export instead of being stored.
- Java and TypeScript only, the languages Checky parses. Gradle coordinates are not read.

## Alternatives rejected

- An org board: `Runner` and `RunContext` are bound to one repo and one clone, and the join would add a second
  run history for a result that is a pure function of the members.
- One board shared by all members: one writer at a time for the whole org, a repo id in every note, and a repo in
  two orgs would be analysed twice.
- Reading `code.symbols` from the org step: it is not exported, it is large, and it would tie the org step to the
  internals of `resolve.imports`.
- Matching only declared dependencies: most code inside one org imports another repo without a version pin.
