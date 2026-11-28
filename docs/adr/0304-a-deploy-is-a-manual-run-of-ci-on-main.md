# 0304. A deploy is a manual run of CI on main

## Status
Accepted. Refines 0271 and 0227.

## Date
2026-11-28

## Context
Every green CI run on `main` deployed (0271). Pull requests are merged often, and each merge changed the
public dashboard a few minutes later. The team wants to choose when the site changes. GitHub can hold a job
until someone approves it (required reviewers on the environment `production`), but on the Free plan only in
public repositories, and this repository is private.

## Decision
- The job `deploy` of `.github/workflows/ci.yml` runs only in a manual run (`workflow_dispatch`) on `main`:
  Actions, CI, "Run workflow" on `main`, or `gh workflow run ci.yml --ref main`. A push to `main` still runs
  every test, builds and smoke-tests the image and pushes it to GHCR, but it does not start it on the server.
- The manual run tests and builds again, then deploys the last commit of `main` at the time of the run. The
  `if` of the job uses no status function, so GitHub adds `success()`: a red job in the run stops the deploy,
  as before.
- The concurrency group of the workflow names the event: `ci-<ref>-<event>`. A manual run does not wait
  behind the run of a merge, and a later merge cannot cancel it while it waits. Two manual runs still wait
  for each other, and the job `deploy` keeps its group `deploy`.

## Consequences
- The site changes only when someone with write access to the repository starts the run. Until then it stays
  on the commit of the last deploy, also when `main` has moved on.
- A deploy takes as long as a CI run, because it tests and builds again: 4 to 8 minutes on `main` on
  2026-11-28.
- Every merge still pushes its image to GHCR.

## Alternatives
- Required reviewers on the environment `production`, so the job of a merge waits for an approval: not
  available for a private repository on the Free plan.
- A separate `deploy.yml` that starts the image of a given commit without a new build: faster, but a second
  workflow that must check on its own that CI was green for that commit. 0271 removed the second workflow.
