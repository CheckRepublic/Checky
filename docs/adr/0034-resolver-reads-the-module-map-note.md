# 0034. The resolver takes the layout from the module.map note

## Status

Accepted

## Date

2026-11-28

## Context

The catalogue says `resolve.imports` reads `code.symbols` and `module.map`. The same patterns are
also reachable as `ctx.repo`. If the resolver used `ctx.repo`, the graph would depend on
something that is not among its inputs, and a changed pattern would not cause a new run.

## Decision

`feed.config` writes everything that decides module, role and language of a file into the
`module.map` note: the module patterns, the source roots, the languages, the exclude, generated
and test patterns and the TypeScript settings. `resolve.imports` builds its matcher from this
note. It reads two more things from Git at the snapshot commit: the tsconfig and the list of
paths (to tell an excluded target from a missing one).

## Consequences

- A change of a pattern gives a new `module.map` note and so a new run of the resolver.
- The graph note is derived from the symbols note and the module map, and says so.
- The payload of `module.map` has more fields than the schema names. The schema allows this.
- A tsconfig that is not valid JSON is recorded as a rejection of the run. The graph is still
  written, and the imports through the lost aliases show up as unresolved.

## Alternatives rejected

- `ctx.repo.module_of` in the resolver with a fingerprint over the configuration: works, but the
  dependency is then invisible on the board.
- Module and role inside every file entry of `code.symbols`: mixes the parse result with configuration.
