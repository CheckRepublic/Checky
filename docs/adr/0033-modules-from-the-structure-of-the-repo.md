# 0033. Modules come from the structure of the repo

## Status

Accepted

## Date

2026-11-28

## Context

The module map must be deterministic and must match what the teams of the repos call a module.
The three repos use three build layouts.

## Decision

- Artemis: a server module is a package under `src/main/java/de/tum/cit/aet/artemis/<module>`
  (33 at head), with the tests under `src/test/java/.../<module>`. A client module is a folder under
  `src/main/webapp/app/<module>`, named `client-<module>`. The UI package under
  `packages/tum-aet-ui` is the module `package-tum-aet-ui`. `src/main/webapp/app/openapi` is
  generated code. Files directly in the two roots (for example `ArtemisApp.java`, `app.routes.ts`)
  have no module.
- Kafka: one pattern per Gradle project of `settings.gradle`, nested projects first
  (`connect/api` is `connect-api`, `storage/api` is `storage-api`). The group is the top-level
  folder of a nested project. Only Java is analysed.
- Hadoop: a module is the folder in front of `src/main/java` or `src/test/java`. A one-off script
  read all 121 `pom.xml` files of the head commit: 78 module folders hold Java, each folder name
  equals the artifactId, and no folder name occurs twice. The group is the top-level project folder.
- Test files get the module of their folder. The module list of the graph counts production
  files only, so a module with tests only is no node.
- History starts on 2023-01-01 (`history_since`) for all three repos.

## Consequences

- Kafka: the Scala code stays out (head: 249 files with 6.0 MiB next to 6,322 Java files with
  71.5 MiB, t0: 422 files with 8.3 MiB). A Java import of a Scala class is unresolved when its
  package also holds Java files, and external otherwise.
- Hadoop: the TypeScript of `hadoop-yarn-capacity-scheduler-ui` (313 files at head) stays out.
- The client folders of Artemis were reorganised between the snapshots, so many client modules
  of t0 have no counterpart at head.
- The share of production files with a module is in the stage 1 report.

## Alternatives rejected

- Modules from a clustering of the graph: not stable between runs and not the words of the team.
- One explicit pattern per Hadoop module: 156 lines that say the same as the folder rule.
- Parsing Gradle or Maven files at run time: a second parser for a list that changes rarely.
