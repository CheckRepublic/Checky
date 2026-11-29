# 0227. The public dashboard runs in Docker behind Cloudflare

## Status

Accepted. Refined by 0271 and 0304.

## Date

2026-11-28

## Context

The team links the dashboard in the final presentation. Judges and the audience open it on their own
devices. It runs on a private VM of a team member, which also runs other services. The address of the VM
must not become known, and a deploy must not give GitHub more than the right to start a new image.

## Decision

- **One image** (`deploy/Dockerfile`): the built Next.js server and the Python venv with `checky`. The Ask
  page runs `/app/.venv/bin/checky ask` directly, so nothing is installed at run time. The image holds no
  data and no secret; `.dockerignore` keeps `.env`, `.git`, boards and `results/` out.
- **Data on a volume**: boards, the export, the usage log and the login state are in `/opt/checky/data`
  (`/data` in the container). A redeploy keeps them, so the spending limit counts across deploys. The model
  config of the image is `deploy/models.yaml`, the one that wrote the answers in `results/`, so a question does
  not ask the saved questions again.
- **Two containers** (`deploy/compose.yaml`): the app, and an nginx that limits requests per address, sets
  `Cache-Control: private, no-store` on every answer and drops headers that are internal to Next.js. Both run
  read-only, without capabilities (nginx keeps the three it needs to switch user), with `no-new-privileges`.
  nginx publishes only `127.0.0.1:8090`.
  Later, after a review: every container has `init: true`, so tini is PID 1 and reaps orphans. With Node as
  PID 1 a rebuild left one zombie `git` per parse worker (the review counted 179 of a limit of 512). The
  limit of nginx on server actions is 60 a minute with a burst of 30: they also open saved answers, and a
  venue shares one address; the app limits the questions (0228). Its 429 is a plain text, which Checky says
  in the chat instead of "I lost the line to the server".
- **Cloudflare in front**: `checky.rocks` is a proxied record (orange cloud), SSL mode Full. The nginx of the
  host takes `checky.rocks` on 443 with its self-signed certificate and passes it to 127.0.0.1:8090. The firewall
  of the host lets ports 80 and 443 in only from Cloudflare's address ranges, for every site on the host, and
  the site allows only those ranges again. So the address of the VM is in no public record, and no request
  reaches the dashboard past Cloudflare.
- **Deploy pipeline** (the job `deploy` of `.github/workflows/ci.yml`, 0271): after CI is green on `main`, GitHub Actions builds the
  image, pushes it to `ghcr.io/checkrepublic/checky:<commit>` and connects by SSH as `checky-deploy`. That user
  has no shell: its key runs only `/usr/local/sbin/checky-deploy` (`deploy/checky-deploy.sh`) through one sudo
  rule. The script accepts only "deploy <40-hex commit> <user>", reads the job's registry token from stdin,
  pulls that one image, logs out and restarts the compose project. The compose file, nginx config and secrets
  on the server belong to root and are not changed by a deploy. The SSH key and the address are secrets of the
  GitHub environment `production`, which only `main` may use.

## Consequences

- Changing compose, nginx or secrets is a manual step on the server; CI changes only the image.
- Anyone who can push to `main` can deploy an image. The image runs without host access, but it holds the
  model keys of `app.env` at run time.
- The Ask page waits at most 90 seconds, under the 100 seconds Cloudflare waits for an answer.
- Not done: a tunnel (`cloudflared`). The firewall rule gives the same result with the setup the other sites of
  the host already use.
