# 0021. Configuration per repo in YAML with module patterns

## Status
Accepted

## Date
2026-11-28

## Context
Modules, tests, generated code and architecture rules differ per repository. The result must be deterministic and must not depend on guesses.

## Decision
- One file per repo: `config/repos/<name>.yaml`, validated by a pydantic model (`RepoConfig`). Unknown extra keys are allowed, for example a `ranking:` override.
- Modules come from patterns. The first matching pattern wins. `{module}` captures one path segment, `**` any rest. A pattern has a name template and a group.
- Source roots (with the role production or test), test patterns, generated paths and excluded paths decide the role of a file.
- The file also holds the snapshots, TypeScript aliases, hand-written rules, saved questions, scanner files and limits.
- Personas default to `config/personas.yaml`.
- Paths may use `${CHECKY_REPOS}`, `${CHECKY_DATA}` and `${CHECKY_ROOT}`.

## Consequences
- Rules in the configuration are marked as approximations when they are checked on imports.
- The plan leaves open how the modules of Kafka and Hadoop come from their build files. It says to check this at the start.

## Alternatives rejected
None named in the build plan.
