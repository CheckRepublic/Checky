# 0035. Which architecture rules the repo files carry

## Status

Accepted. Refined by 0343.

## Date

2026-11-28

## Context

A rule note must cite a place in the repo that states the rule. The check works on imports,
so every rule is an approximation of its source and says so.

## Decision

- Artemis `module-api-access` (allowed_access): mirrors
  `AbstractModuleAccessArchitectureTest`. Other modules may use a module only through `api`,
  `domain` and `dto`. Twelve modules have a test that extends it (athena, atlas, exam, fileupload,
  hyperion, iris, lecture, lti, modeling, plagiarism, text, tutorialgroup). Their
  `getIgnoredClasses()` lists are copied as fully qualified class names. The other 21 modules are
  exempt (`exempt_modules`).
- Artemis `aiworker-not-hyperion` (forbidden_dependency): from
  `documentation/docs/developer/hyperion/worker-modules.mdx`.
- Kafka: eleven forbidden_dependency rules `<module> must not depend on core`. Source: the line
  `<disallow pkg="kafka" />` ("no one depends on the server") in the import control file that
  `build.gradle` binds to the Gradle project. All Java files of `core` are in the package `kafka`.
- Hadoop: no rules. The poms ban imports of library classes (restrict-imports rules, for example
  Guava) and, inside `hadoop-aws`, MapReduce imports outside the committer code. None of them is
  a rule between modules, so none fits the two rule types.

## Consequences

- The Artemis lists are those of the head commit and are applied to both snapshots.
- The Kafka rules mirror one statement of the import control files, not their allow lists.
  `core` is mostly Scala, which is not analysed, so only Java imports can violate them.
- The other tests of the Artemis test class (API classes inherit from `AbstractApi`, ignore lists
  hold no repositories) are not mirrored.

## Alternatives rejected

- The Kafka allow lists as rules: package level, not module level, and no rule type fits.
- No rules for Kafka: the import control files are checked by the build and state the layering.
