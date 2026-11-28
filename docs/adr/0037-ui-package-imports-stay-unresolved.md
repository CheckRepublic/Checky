# 0037. Imports of the Artemis UI package stay unresolved by default

## Status

Superseded by 0039

## Date

2026-11-28

## Context

The Artemis client imports its UI package as `@tumaet/ui-angular/<part>`. The tsconfig maps this
to `packages/tum-aet-ui/dist`, a built folder that is not in the repo. At head these are 2,443
imports. `packages/tum-aet-ui/package.json` names the source entry points under `exports`
(`"./button": "./src/lib/button/index.ts"`).

## Decision

The resolver follows the tsconfig only. The imports stay unresolved and lower the TypeScript
resolution rate at head to 90.9%. The repo file can state aliases by hand
(`typescript.aliases`). The two lines for the UI package are in `config/repos/artemis.yaml` as
a comment, switched off.

## Consequences

- At head the dependency of the client modules on the UI package is missing in the graph.
- Measured with the two lines switched on: TypeScript rate 100.0% (1 unresolved), 2,442 more
  heuristic references, 2,108 more file edges, 32 more module edges. They carry flag 1 because
  they land on an index file.

## Alternatives rejected

- Reading `exports` of every `package.json` in the resolver: a third resolution mechanism for
  one package.
- Switching the lines on in this step: the build spec says these imports stay unresolved.
