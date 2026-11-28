# 0271. CI builds the image once, and the deploy runs that image

## Status
Accepted. Refines 0227. Refined by 0304 (only a manual run deploys).

## Date
2026-11-28

## Context
CI built the image of `deploy/Dockerfile` for the smoke test (`deploy/smoke.sh`) and threw it away. After a green CI
run on `main`, the separate workflow `deploy.yml` built the image again, pushed it to GHCR and deployed it. So every
commit on `main` built the image twice, and the deployed image was not the one the smoke test had checked.

## Decision
- The job `image` of `.github/workflows/ci.yml` builds the image once with Buildx and the GitHub Actions cache, as
  `checky-local` and `ghcr.io/checkrepublic/checky:<commit>`. `deploy/smoke.sh` runs that image
  (`CHECKY_SMOKE_BUILD=no`); without the variable it builds as before.
- On `main` (push or a manual run) the same job pushes the tested image to GHCR. The job `deploy` in the same
  workflow needs `python`, `dashboard` and `image` and starts the image on the server, as 0227 describes.
- `deploy.yml` is removed. A manual deploy is a manual run of CI on `main`.
- A new push stops an older CI run only on pull requests. On `main` a run is never stopped, so a deploy does
  not end halfway; the deploy job also has the concurrency group `deploy`.

## Consequences
- The deployed image is the image the smoke test ran.
- A deploy no longer waits for a second build.
- Runs on `main` wait for each other instead of being stopped.

## Alternatives
- Keep `deploy.yml` and pass the image from CI as an artifact: still two workflows, and `workflow_run` runs the
  workflow file of the default branch, not of the commit.
