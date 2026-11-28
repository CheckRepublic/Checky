# 0061. How detector.rules checks a rule

## Status

Accepted. Refined by 0155 and 0237.

## Date

2026-11-28

## Context

The repos state rules of two types (record 0035). The graph knows file edges from imports, with a flag for heuristic edges. The Artemis rule comes from an architecture test that looks at the target of a dependency: is the target class in an allowed package of its module, or on the ignore list of that module. A rule can also rest on a decision, and a derived decision is only a draft (record 0120).

## Decision

- `allowed_access`: an edge between two production files under `modules_under` is a violation when the target lies outside the allowed sub-packages of its module. The sub-package is the first folder below the module folder. A file directly in the module folder is outside.
- Exceptions look at the target only, like the test: a target module in `exempt_modules` is not checked, and a target class on the ignore list of its module is allowed. A class name matches the file whose path ends with the name. A nested class matches the file of its outer class. The source module and the source class play no role.
- `forbidden_dependency`: every production file edge from module `from` to module `to`.
- One finding per rule, source module and target module, with up to ten import lines. Heuristic edges count and are named in the summary, the measures and the role of the location. Per rule the pairs with the most imports are written, up to `max_candidates_per_detector`. The log names the total, and a rule.check note states it (0155).
- A rule rests on a decision when it names one in the field `adr`, or when its `source_path` is the file of a decision. Such a rule is checked only while a decision with origin "documented" or "confirmed" that is neither superseded nor rejected stands behind it. The finding then also gets a `violates` relation to the decision. A rule without a decision is always checked.

## Consequences

- Measured on Artemis for `module-api-access`: 201 imports in 60 module pairs at t0, 2 at pre-13013, 1 at post-13013, 1 at head. The import of `TextExerciseRepository` in `ExerciseVersionService.java` (line 44) is found before pull request 13013 and is gone after it.
- The modules with a test and the ignore lists are those of the head commit. The numbers at older snapshots say how far the code was from the rule of today, not how many tests failed then.
- Kafka: no violation of the eleven rules at t0 and at head. Hadoop has no rules.
- A rule that names a decision which is not on the board is not checked. The log says so.

## Alternatives rejected

- Exempt a module also as the source: the expected finding "exercise uses text outside its api" has an exempt source.
- Ignore a class also as the source: the test does not do that, and real violations would be hidden.
- One finding per import line: 201 findings at t0 for one rule.
