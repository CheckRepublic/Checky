# Plan 003: CI runs every dashboard test suite, the type check and the ask regression test

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 7af20e9..HEAD -- .github/workflows/ci.yml dashboard/package.json dashboard/README.md docs/adr/0028-one-ci-workflow.md`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P1 (before the submission; CI only, the image does not change)
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none (merge after plan 001, see "Git workflow")
- **Category**: tests
- **Planned at**: commit `7af20e9`, 2026-11-28

## Why this matters

Every green CI run on `main` deploys checky.rocks. The dashboard job runs only 3 of the 7 node test suites,
no type check and not the ask regression test. So a change that breaks the start page (`src/lib/today.ts`),
the verdict ledger (`src/lib/verdict.ts`), the findings list (`src/lib/findings.ts`) or triage can deploy green.
On a clean copy of commit `680bff7` on 2026-11-28 every one of them passed: `test:verdict` 15/15,
`test:findings` 9/9, `test:triage` 3/3, `scripts/today.test.mjs` 16/16, `pnpm typecheck` clean, and
`scripts/test-ask.mjs` 7/7 after `pnpm build`. Each suite takes under one second. Adding them costs almost
nothing and closes the gap.

## Current state

- `.github/workflows/ci.yml:30-49`, job `dashboard` (Node 22, pnpm 11):
  ```yaml
        - run: pnpm install --frozen-lockfile
        - run: pnpm lint
        - run: pnpm test:auth
        - run: pnpm test:decisions
        - run: pnpm test:checky
        - run: pnpm build
  ```
- `dashboard/package.json`, `scripts`:
  ```json
      "test:findings": "node --conditions=react-server --test scripts/findings.test.mjs",
      "test:auth": "node --test scripts/auth.test.mjs",
      "test:decisions": "node --test scripts/strip.test.mjs scripts/sources.test.mjs",
      "test:checky": "node --test scripts/checky.test.mjs",
      "test:verdict": "node --test scripts/verdict.test.mjs",
      "test:triage": "node --conditions=react-server --test scripts/triage.test.mjs",
      "typecheck": "NEXT_TELEMETRY_DISABLED=1 next typegen && tsc --noEmit",
  ```
- `dashboard/scripts/today.test.mjs` has no script. Its header says:
  `// Run: node --conditions=react-server --test scripts/today.test.mjs`.
- `dashboard/scripts/test-ask.mjs` has no script. Its first line: `// Regression tests against the production
  dashboard. Run pnpm build first.` It copies `dashboard/sample-results` to a temp folder and starts the built
  app. `dashboard/README.md` (section "Ask regression tests") runs it with
  `pnpm exec node --experimental-strip-types --test scripts/test-ask.mjs`. It imports `../src/lib/askThrottle.ts`.
- `docs/adr/0028-one-ci-workflow.md` is "Accepted" and still lists the dashboard job as install and build only.

The node tests import `.ts` files directly. That works on Node 22 in CI today (`test:checky` does it). The
baseline ran on Node 24; whether `today.test.mjs` and `test-ask.mjs` pass on Node 22 is first proven by the
CI run of the PR.

## Commands you will need

| Purpose | Command (in `dashboard/`) | Expected on success |
|---|---|---|
| Install | `pnpm install --frozen-lockfile` | exit 0 |
| Lint | `pnpm lint` | exit 0 |
| Type check | `pnpm typecheck` | exit 0 |
| All unit suites | `pnpm test` (after step 1) | every suite `ℹ fail 0`, exit 0 |
| Build | `pnpm build` | exit 0 |
| Ask regression | `pnpm test:ask` (after step 1 and a build) | `ℹ fail 0`, exit 0 |

## Scope

**In scope**: `dashboard/package.json` (scripts only), `.github/workflows/ci.yml` (job `dashboard` only),
`dashboard/README.md` (the line that names the test commands, and the section "Ask regression tests"),
`docs/adr/NNNN-ci-runs-every-dashboard-test.md` (create), `docs/adr/0028-one-ci-workflow.md` (Status line only),
`docs/adr/README.md` (script).

**Out of scope**: the test files themselves, the `python` and `image` jobs, `deploy/*`, dependencies.

## Git workflow

- Branch `ci/run-every-dashboard-test` from the latest `origin/main`. Commit message, for example:
  `ci: run every dashboard test suite, the type check and the ask regression test`.
- Push and open a PR; the PR's CI run is the real check on Node 22. **Do NOT merge**: a merge deploys and
  restarts the watcher on the server. Merge after plan 001, when the maintainer agrees.

## Steps

### Step 1: Add the missing scripts

In `dashboard/package.json`, add three scripts (keep the others as they are):

```json
    "test:today": "node --conditions=react-server --test scripts/today.test.mjs",
    "test:ask": "node --experimental-strip-types --test scripts/test-ask.mjs",
    "test": "pnpm test:auth && pnpm test:decisions && pnpm test:checky && pnpm test:verdict && pnpm test:findings && pnpm test:triage && pnpm test:today",
```

`test` does not include `test:ask`, because that one needs a build first.

**Verify** (in `dashboard/`): `pnpm install --frozen-lockfile && pnpm test` → exit 0, and the output shows
7 suites with `ℹ fail 0`.

### Step 2: Run them in CI

In `.github/workflows/ci.yml`, job `dashboard`, replace the three `test:*` steps with the full set, and run the
ask regression test after the build:

```yaml
      - run: pnpm install --frozen-lockfile
      - run: pnpm lint
      - run: pnpm typecheck
      - run: pnpm test
      - run: pnpm build
      - run: pnpm test:ask
```

**Verify** (locally, in `dashboard/`): `pnpm typecheck && pnpm build && pnpm test:ask` → exit 0, `ℹ fail 0`.

### Step 3: Update the docs and record the change

1. `dashboard/README.md`: in the command block at the top, add `pnpm test` next to `pnpm lint && pnpm typecheck`.
   In "Ask regression tests", say the command is `pnpm test:ask` after `pnpm build`.
2. Create `docs/adr/NNNN-ci-runs-every-dashboard-test.md` (next free number on `origin/main`), format of
   `docs/adr/0290-...md`. Status "Accepted. Refines 0028." Context: the 4 suites, the type check and the ask
   test that CI did not run, every green `main` deploys. Decision: the CI steps of step 2, and `pnpm test` as the
   one command for the unit suites. Consequences: a few seconds more per CI run; a new suite must be added to
   `test`. Alternatives rejected: a glob over `scripts/*.test.mjs` (two suites need `--conditions=react-server`
   and `test-ask.mjs` needs a build).
3. In `docs/adr/0028-one-ci-workflow.md`, change the Status line to `Accepted. Refined by NNNN.`
4. `python3 -I scripts/adr_index.py` (from the repository root).

**Verify**: `grep -n "NNNN" docs/adr/README.md` (with your number) → 1 match.

### Step 4: Prove it in CI

Push the branch and open the PR.

**Verify**: `gh pr checks <PR number> --watch=false` (or the PR page) → the `dashboard` job is green and its
log shows the `pnpm test` and `pnpm test:ask` steps passing.

## Test plan

No new tests. The change runs existing suites. The proof is the green `dashboard` job on the PR, on Node 22.

## Done criteria

- [ ] `pnpm test` (in `dashboard/`) exits 0 locally
- [ ] `pnpm typecheck && pnpm build && pnpm test:ask` exit 0 locally
- [ ] `grep -c "run: pnpm test" .github/workflows/ci.yml` → 2 (`pnpm test` and `pnpm test:ask`)
- [ ] The PR's `dashboard` job is green
- [ ] `git status` shows only in-scope files
- [ ] `plans/README.md` status row updated

## STOP conditions

- A suite that passes locally fails only in CI on Node 22 (for example `registerHooks` or type stripping is
  missing). Report the job log. Do not raise the Node version and do not drop the suite without the maintainer.
- `pnpm test:ask` fails locally after a clean `pnpm build`. Report the failing test name.
- `pnpm typecheck` fails. Report the first errors; do not edit source files to fix them in this plan.

## Maintenance notes

- A new `scripts/*.test.mjs` file must be added to the `test` script, or CI will not run it.
- `test:ask` uses the sample data in `dashboard/sample-results`. When `pnpm sample` writes that data again, run
  `pnpm build && pnpm test:ask` before pushing.
