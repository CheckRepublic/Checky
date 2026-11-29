# 0323. A deploy can run from a machine of the team

## Status
Accepted. Extends 0271 and 0304.

## Date
2026-11-29

## Context
The image is built and deployed by a manual run of CI on `main` (0271, 0304). The GitHub account has no runner minutes left, so no deploy is possible that way. A deploy through CI also changes only the image: `compose.yaml` and `nginx.conf` on the server stay as they were installed by hand. On 2026-11-29 the server still ran with a budget of 10 USD per day and without the unbuffered location for the live status, a day after both were merged.

## Decision
- `just deploy [host]` (`deploy/local-deploy.sh`) builds `deploy/Dockerfile` for linux/amd64 on the machine of a team member, from the commit that is checked out, and tags it `ghcr.io/checkrepublic/checky:<commit>` like CI does.
- The image goes to the server over SSH (`docker save | docker load`), not through the registry: no registry token is needed.
- `compose.yaml` and `nginx.conf` of the same commit go along. The earlier files stay as `*.bak-<time>`. `docker compose config` checks the new file before anything starts, nginx is made again when its file changed (a file mounted alone keeps its old version), and the deploy fails when the login page does not answer or `/` answers without a login, as in CI.
- The working tree must be clean, so an image is always one commit. A commit that is not on `origin/main` is deployed with a note.
- The server keeps the three newest images of Checky; the disk is shared with other services.
- `just check` runs the checks of CI, `just ship` runs them and then deploys, `just logs` shows the last lines of the containers.

## Consequences
- A deploy needs SSH with sudo on the server, not the restricted key of CI. Only someone with that access can run it.
- The deploy takes about as long as the build on the machine: the Next.js build runs under emulation on an ARM Mac.
- About 300 MB go over SSH per deploy.
- The deploy of CI stays as it is and can be used again when there are runner minutes. It still leaves `compose.yaml` and `nginx.conf` as they are.

## Alternatives rejected
- Push the local build to the registry and call the deploy key: it needs a registry token with write rights on every machine, and it still leaves the files of the server as they are.
- Build on the server: it needs the source and the build tools there, and a build there competes with the services on the same machine.
