# 0032. The import resolver never guesses an edge

## Status

Accepted. Refined by 0237 and 0305.

## Date

2026-11-28

## Context

Every later statement (cycles, rule violations, drift) rests on the dependency graph. A wrong
edge becomes a wrong finding with a real file and line behind it. The challenge asks for the
counts of resolved, open and excluded imports per repo.

## Decision

An edge is written only when the target file is known. Each reference falls into one class:

| Class | Meaning | Edge |
|---|---|---|
| resolved | an import that names one file of the repo | flag 0 |
| heuristic | Java: wildcard import or access inside a package, both matched through the type names the file uses. TypeScript: an import that lands on an index file | flag 1 |
| external | names nothing in the repo | none |
| excluded | TypeScript: the target is a file of the repo that is not analysed (generated, asset) | none |
| unresolved | points into the repo, but no single file was found | none |

`resolution rate = (resolved + heuristic) / (resolved + heuristic + unresolved)`.

Java rules:
- An index of fully qualified type names (package plus type, nested types included) gives the file.
  Segments are cut from the right, so a static import loses its member.
- The package of an import is the part before the first capitalised segment. An import that
  finds no type is unresolved when that package has files in the repo, and external otherwise.
- A type name in several files: the file in the module of the importer wins, then the production
  file. When more than one stays, the reference is unresolved (`ambiguous`).
- Production code never resolves to a test file. When production code imports a type that only
  test code declares, the import is unresolved and is not counted as `ambiguous`.
- A wildcard import of a repo package with no matching use is unresolved.
- Fully qualified names inside the code, reflection and injection by name are out of scope.

TypeScript rules: relative paths, the `paths` and `baseUrl` of the tsconfig at the snapshot commit
(`extends` is not followed), then `.ts`, `.tsx`, `.d.ts`, `/index.ts`, `/index.tsx`. Re-exports and
dynamic `import()` count as imports. A bare package name is external. An alias whose target is
not in the repo is unresolved.

One edge per pair of files: the surest flag, then the first line. Edges between production files
are in `edges`. Every edge that starts or ends in a test file is in `test_edges`.

## Consequences

- Checked on the six graphs of the three repos (439,451 edges): every edge cites a line that names
  a type declared in the target file (Java), the path of the target (TypeScript), or is the
  wildcard import behind a heuristic edge.
- Imports of code that the build generates are missing in the graph. They are unresolved only
  when their package also has an analysed file: the Kafka message classes (`common.message`,
  2,096 imports at head), the JPA metamodel of Artemis (71), Hadoop protobuf classes in packages
  such as `yarn.proto`. The rate counts these.
- An import into a package that only the build fills counts as external, by the package rule
  above. The rate does not see it. Measured at head on 28 November:
  - Kafka: 875 imports under `org.apache.kafka` and `kafka` are external. 854 name generated
    packages (`coordinator.group.generated` 410, `common.metadata` 353), 20 name Scala packages
    of core, which are not analysed, and 1 names a shaded library. Counted as unresolved, they
    would lower the Kafka rate from 95.3 to 94.1 percent.
  - Hadoop: 2,150 imports under `org.apache.hadoop` (without `thirdparty` and `hbase`) are
    external. 2,127 name protobuf packages (`hdfs.protocol.proto` 1,259, `ipc.protobuf` 116).
    Counted as unresolved, they would lower the Hadoop rate from 98.6 to 97.0 percent.
- A library that shares a package name with repo code is counted as unresolved, not external.
- Access inside a package is heuristic, so a large share of the Java edges carries flag 1.
- A file with two top-level types is the target of edges that name the second type, not the file.

## Alternatives rejected

- Edges to every file of a wildcard-imported package: guesses most of them.
- Counting every import without a file as external: the rate would always be near 100%.
- Path guessing for missing Java types: links to the wrong copy when a class exists twice.
