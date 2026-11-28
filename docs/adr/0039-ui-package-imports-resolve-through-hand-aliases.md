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

## Consequences

Measured at head: the TypeScript resolution rate rises to 100.0 percent and the graph gains 32 module
edges. The confidence factor of a finding drops when it rests on these edges, because heuristic edges
count against it. If the package moves, the two lines must be updated.

## Alternatives rejected

Leaving the imports unresolved (0037): the graph misses real dependencies of the client.
Reading the `exports` map automatically: more code for one repository.
