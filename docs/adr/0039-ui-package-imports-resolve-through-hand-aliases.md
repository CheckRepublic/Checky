# 0039. Imports of the Artemis UI package resolve through two hand-written aliases

## Status

Accepted. Supersedes 0037.

## Date

2026-11-28

## Context

Artemis imports `@tumaet/ui-angular` in more than 2,400 places. The tsconfig alias points to a built
folder that is not in the repository, so 0037 left these imports unresolved. The TypeScript resolution
rate at head then was 90.9 percent, and the client modules looked less connected than they are.
`packages/tum-aet-ui/package.json` names the source entry points of the package under `exports`.

## Decision

`config/repos/artemis.yaml` maps `@tumaet/ui-angular` and `@tumaet/ui-angular/*` to the source files of
the package. The resulting edges are flagged heuristic, because the mapping is written by hand and not
read from the build.

The same file maps `test/*` to `src/test/javascript/spec/*`. Artemis defines this alias in
`config/client/tsconfig.spec.json`, not in the root `tsconfig.json`, and the resolver reads only the
root file. The spec files import their test helpers through it. These edges are heuristic for the same
reason.

## Consequences

Measured at head: the TypeScript resolution rate rises to 100.0 percent and the graph gains 32 module
edges. The confidence factor of a finding drops when it rests on these edges, because heuristic edges
count against it. If the package moves, the two lines must be updated.

Measured at head for `test/*` (commit d8fc4519, 28 November): 1,975 imports that counted as external
now give heuristic edges. TypeScript counts before and after: heuristic 2,485 and 4,460, external
17,429 and 15,444, excluded 689 and 699, resolved 24,390 and unresolved 1 both times. The rate stays at
100.0 percent, because external imports were never part of it. The graph gains 1,974 test edges
(32,878 to 34,852). Each of them starts and ends in a test file, so the 38,669 file edges between
production files and the 789 module edges do not change. The heuristic share of the TypeScript imports
with a target rises from 9.2 to 15.5 percent, all of it in test edges. The alias does nothing at t0,
where the spec files used relative paths. The imports appear from the snapshot 2025-07 on.

## Alternatives rejected

Leaving the imports unresolved (0037): the graph misses real dependencies of the client.
Reading the `exports` map automatically: more code for one repository.
