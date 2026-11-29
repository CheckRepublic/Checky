# 0343. Artemis carries eleven rules, entered by hand

## Status

Accepted. Refines 0035.

## Date

2026-11-29

## Context

The briefing of Artemis said "2 rules checked". The number is the count of the entries under `rules:` in
`config/repos/artemis.yaml` (record 0035), and Artemis states more rules than these two. A thinker that finds the
rules of a repo by itself was discussed and set aside: the rules stay entries that a person writes into the repo
file. The check knows two rule types, both on imports between modules (record 0061).

## Decision

Every rule that Artemis states and that fits one of the two types is entered. Read at `origin/develop` of
2026-11-28 (da10910377):

- Six rules `aiworker must not depend on <module>` for programming, exercise, iris, athena, localci and localvc.
  Source: `AiWorkerArchitectureTest.reusableInfrastructureCannotDependOnAWorkload`, which names seven packages.
  The seventh, hyperion, is the rule `aiworker-not-hyperion` that exists already.
- Three rules for the layers of the client: `client-foundation` must not depend on `client-shared-ui` or on
  `client-editor`, and `client-shared-ui` must not depend on `client-editor`. Source: the three
  `no-restricted-imports` blocks in `eslint.config.mjs`. Their origin is `architecture_test`, as for the import
  control files of Kafka: a check that the build runs.
- `module-api-access` now also covers the module aiworker. `AiWorkerAccessArchitectureTest` checks the same three
  packages (api, domain, dto) for it, with no ignored classes.
- The module sharing, new on 2026-11-28, is exempt from `module-api-access`. Its test forbids every use by
  another module, which is a different rule.

`config/repos/artemis-demo.yaml` carries the same list.

## Consequences

- The briefing of Artemis says "11 rules checked".
- Measured at t0, pre-13013, post-13013, d30, prev and head (da10910377): no import breaks one of the nine new
  rules. The numbers of `module-api-access` stay the same: 200 imports in 60 module pairs at t0, 1 import at
  pre-13013, none at the four later snapshots.
- A rule about a module that a snapshot does not have yet is checked there and has no break. aiworker is missing
  at t0, pre-13013 and post-13013, and the three client modules are missing at t0.
- Not entered, because no rule type fits:
  - rules about packages inside a module, for example that the runtime of Hyperion must not use server code;
  - rules about single classes, for example that the mail services must not use domain classes;
  - "no module depends on sharing" and "sharing uses only core", which would be one entry per other module;
  - rules about annotations, names, libraries and endpoints, which are most of the architecture tests.

## Alternatives rejected

- A thinker that reads the tests and writes the rules: too large for now, and a model would have to say for
  every test whether a check on imports can mirror it.
- A rule of its own for the access test of aiworker: an `allowed_access` rule checks every module that is not
  exempt, so the rule would need a list of all other modules, and a new module would be checked by mistake.
- One rule per module for "no module depends on sharing": 34 entries for one statement.
