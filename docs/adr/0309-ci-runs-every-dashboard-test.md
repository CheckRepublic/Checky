# 0309. CI runs every dashboard test suite, the type check and the ask regression test

## Status

Accepted. Refines 0028.

## Date

2026-11-29

## Context

The job `dashboard` of `.github/workflows/ci.yml` ran `pnpm lint`, six of the ten node test suites
(`test:auth`, `test:decisions`, `test:checky`, `test:explain`, `test:ask`, `test:pipeline`) and `pnpm build`.
It did not run four suites: `test:verdict`, `test:findings`, `test:triage` and `scripts/today.test.mjs`, which
had no script. It did not run `pnpm typecheck`. It did not run the ask regression test `scripts/test-ask.mjs`,
which starts the built app on a copy of the sample export.

A deploy is a manual run of CI on `main` (0304), and its job `deploy` needs the job `dashboard`. A test that
CI does not run cannot stop a deploy. A change that breaks the start page (`src/lib/today.ts`), the verdict
ledger, the findings list or triage could be deployed with every check green.

Main already has the script `test:ask`, for the unit suite `scripts/ask.test.mjs` (0299). The regression test
needs another name.

## Decision

- `dashboard/package.json` gets three scripts:
  - `test:today` runs `scripts/today.test.mjs` with `--conditions=react-server`.
  - `test:ask-regression` runs `scripts/test-ask.mjs` with `--experimental-strip-types`. It needs `pnpm build`
    first.
  - `test` runs the ten unit suites one after the other: `test:auth`, `test:decisions`, `test:checky`,
    `test:verdict`, `test:findings`, `test:triage`, `test:today`, `test:ask`, `test:explain` and
    `test:pipeline`. It is the one command for the unit suites, locally and in CI. It does not run
    `test:ask-regression`, because that one needs a build.
- The job `dashboard` runs these steps: `pnpm install --frozen-lockfile`, `pnpm lint`, `pnpm typecheck`,
  `pnpm test`, `pnpm build`, `pnpm test:ask-regression`.

## Consequences

- Locally on Node 22.23.2 on 2026-11-29: `pnpm typecheck` took 2 seconds, `pnpm test` 13 seconds for all ten
  suites (116 tests), and `pnpm test:ask-regression` 2 seconds after the build (7 tests). The first CI run on
  Node 22 shows the time there.
- A new suite must be added to `test`, or CI does not run it.
- When `pnpm sample` writes `dashboard/sample-results` again, run `pnpm build && pnpm test:ask-regression`
  before a push.

## Alternatives rejected

- A glob over `scripts/*.test.mjs`: four suites need `--conditions=react-server` and the others do not, and
  `scripts/test-ask.mjs` needs a build and does not match the glob.
- One CI step per suite, as before: every new suite then needs a change to `ci.yml`, and the command in CI is
  not the one people run locally.
