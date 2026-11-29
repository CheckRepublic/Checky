# 0028. One CI workflow for Python tests, lint and the dashboard build

## Status
Accepted. Refined by 0309.

## Date
2026-11-28

## Context
The work is split into stacked pull requests. Each one must be testable on its own.

## Decision
- One GitHub Actions workflow, `.github/workflows/ci.yml`. It runs on pushes to `main` and on pull requests. A new push cancels the older run of the same ref.
- Job `python`: Python 3.13 with uv, `uv sync`, `uv run ruff check`, `uv run pytest` with `CHECKY_LLM_MODE=fake`.
- Job `dashboard`: Node 22 with pnpm, `pnpm install --frozen-lockfile`, `pnpm build`. It runs only when `dashboard/package.json` exists.
- The tests never call a paid model.

## Consequences
- Every pull request shows the same three checks: tests, lint, dashboard build.
- Stages without a dashboard do not fail the dashboard job.

## Alternatives rejected
None named in the build plan.
