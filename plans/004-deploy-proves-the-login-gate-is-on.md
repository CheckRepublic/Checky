# Plan 004: The deploy fails when the public site answers without a login

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 7af20e9..HEAD -- deploy/checky-deploy.sh dashboard/src/proxy.ts dashboard/src/lib/auth.ts README.md`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P1 (before the submission)
- **Effort**: S
- **Risk**: LOW (a wrong check makes the deploy job red after the containers already run; it cannot stop them)
- **Depends on**: none
- **Category**: security
- **Planned at**: commit `7af20e9`, 2026-11-28

## Why this matters

https://checky.rocks must serve nothing before a login (ADR 0228). The gate is on only when `CHECKY_AUTH` is
exactly `on` (`dashboard/src/lib/auth.ts`). The image sets `CHECKY_AUTH=on`, but the server's `app.env` is read
after it and can override it (for example with `true`, `ON` or an `off` left from a test). Then the public
site runs as an open admin dashboard: anyone could ask paid questions, give verdicts and dismiss findings.
Today nothing would notice: the deploy script and the container health check only test that `/login` answers
200, and `/login` answers 200 with the gate on or off. The CI smoke test runs with `CHECKY_AUTH: "off"`.
This plan makes the deploy check, through nginx, that a request without a cookie is refused.

## Current state

- `deploy/checky-deploy.sh:31-41` (installed on the server as `/usr/local/sbin/checky-deploy`, owned by root;
  the CI `deploy` job runs it through SSH as `deploy <sha> <user>`, see ADR 0227):
  ```bash
  docker compose --env-file image.env up -d --remove-orphans --wait --wait-timeout 120
  # Ready means: the login page answers through nginx, as a visitor reaches it.
  for _ in $(seq 1 30); do
    if curl -fsS -o /dev/null http://127.0.0.1:8090/login; then
      echo "deployed $image"
      exit 0
    fi
    sleep 2
  done
  echo "the login page does not answer through nginx after the deploy of $image" >&2
  exit 1
  ```
  The script runs with `set -euo pipefail`.
- `dashboard/src/proxy.ts:13-30`: with the gate on, a request without a valid cookie gets a 303 redirect to
  `/login` only when it is a `GET` that accepts `text/html` and has no `rsc` header; every other request gets
  `401` with the text "Login required.". `curl` sends `Accept: */*`, so `curl http://127.0.0.1:8090/` gets
  `401` with the gate on. With the gate off, the proxy passes and `/` renders the home page (not 401).
- `dashboard/src/lib/auth.ts:25-27`: `authEnabled()` is true only for `CHECKY_AUTH === "on"`.
- Local login for a test (README, section "Public deployment"): `CHECKY_AUTH=on CHECKY_COOKIE_SECURE=off
  CHECKY_JWT_SECRET=<32+ characters> CHECKY_PASSWORD_HASHES=read:<hash>,ask:<hash>,admin:<hash> pnpm start` in
  `dashboard/`. A hash comes from `printf %s "<password of 12+ characters>" | node scripts/hash-password.mjs`.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Syntax | `bash -n deploy/checky-deploy.sh` | exit 0, no output |
| Shell lint (if installed) | `shellcheck deploy/checky-deploy.sh` | exit 0 |
| Dashboard build | `cd dashboard && pnpm install --frozen-lockfile && pnpm build` | exit 0 |

## Scope

**In scope**: `deploy/checky-deploy.sh`, `README.md` (one sentence in "Public deployment"),
`docs/adr/NNNN-the-deploy-checks-that-the-login-gate-is-on.md` (create), `docs/adr/README.md` (script).

**Out of scope**: `dashboard/src/proxy.ts` and `auth.ts` (no behaviour change), `.github/workflows/ci.yml`
(the public URL goes through Cloudflare, which may challenge a CI runner), `deploy/compose*.yaml`, `smoke.sh`.

## Git workflow

- Branch `deploy/prove-login-gate` from the latest `origin/main`. Commit message, for example:
  `deploy: fail when the public site answers without a login`.
- Push and open a PR. **Do NOT merge** without the maintainer (a merge deploys). After the merge the change is
  NOT live: the maintainer must install the script on the server by hand (step 4).

## Steps

### Step 1: Check the gate after the login page answers

In `deploy/checky-deploy.sh`, inside the loop, after the `/login` probe succeeds and before `echo "deployed
$image"`, check the answer to `/` without a cookie. Target shape:

```bash
for _ in $(seq 1 30); do
  if curl -fsS -o /dev/null http://127.0.0.1:8090/login; then
    # The login gate must be on: a request without a session cookie is refused (docs/adr/NNNN).
    gate="$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8090/)"
    if [[ "$gate" != "401" ]]; then
      echo "the dashboard answers $gate without a login after the deploy of $image: check CHECKY_AUTH in app.env" >&2
      exit 1
    fi
    echo "deployed $image"
    exit 0
  fi
  sleep 2
done
```

**Verify**: `bash -n deploy/checky-deploy.sh` → exit 0. If `shellcheck` is installed: `shellcheck deploy/checky-deploy.sh` → exit 0.

### Step 2: Prove the probe against a local dashboard, gate on and off

In `dashboard/` (after `pnpm build`):

1. Make a hash: `H=$(printf %s "local-test-password-1" | node scripts/hash-password.mjs)`.
2. Start with the gate on: `CHECKY_AUTH=on CHECKY_COOKIE_SECURE=off CHECKY_JWT_SECRET=$(printf 'x%.0s' $(seq 1 40)) CHECKY_PASSWORD_HASHES="read:$H,ask:$H,admin:$H" CHECKY_RESULTS_DIR=./sample-results PORT=3123 pnpm start &`, wait until `curl -s -o /dev/null http://127.0.0.1:3123/login` works.
3. `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3123/` → `401`. Stop the server.
4. Start again without `CHECKY_AUTH` (same command without `CHECKY_AUTH=on`), then
   `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3123/` → anything but `401` (for example `200`). Stop the server.

**Verify**: the two codes are `401` and not `401`, in that order. Write both into the PR text.

### Step 3: Document and record

1. `README.md`, section "Public deployment", after the sentence about every green CI run deploying: add "The
   deploy fails when `/` answers without a login, so a wrong `CHECKY_AUTH` in `app.env` turns the job red."
2. Create `docs/adr/NNNN-the-deploy-checks-that-the-login-gate-is-on.md` (next free number on `origin/main`,
   format of `docs/adr/0290-...md`). Status "Accepted. Refines 0227 and 0228." Context: "Why this matters".
   Decision: step 1. Consequences: the containers already run when the check fails, so the job turns red but the
   open site stays until someone fixes `app.env`; the script must be installed by hand. Alternatives rejected:
   a check in CI against the public URL (Cloudflare may challenge a CI runner), a smoke test with the gate on
   (it tests the image, not the server's `app.env`, which is the risk).
3. `python3 -I scripts/adr_index.py`.

**Verify**: `grep -n "answers without a login" README.md` → 1 match.

### Step 4: Hand-over for the server

Add to the PR text, as the first lines: "After merge, install the script on the server by hand:
`sudo install -o root -g root -m 0755 deploy/checky-deploy.sh /usr/local/sbin/checky-deploy`. Until then the
deploy runs the old script." Do not connect to the server yourself.

## Test plan

- Manual probe of step 2 (gate on gives 401, gate off does not).
- `bash -n` (and `shellcheck` when available) on the script.

## Done criteria

- [ ] `bash -n deploy/checky-deploy.sh` exits 0
- [ ] `grep -n "%{http_code}" deploy/checky-deploy.sh` → 1 match
- [ ] Step 2 gave `401` with the gate on and another code with it off (both in the PR text)
- [ ] The PR text starts with the install command of step 4
- [ ] A new ADR exists and the index lists it
- [ ] `git status` shows only in-scope files
- [ ] `plans/README.md` status row updated

## STOP conditions

- With the gate on, `/` does not answer `401` in step 2 (the proxy changed). Report the code and the headers
  (`curl -si http://127.0.0.1:3123/ | head -5`).
- The script on `main` no longer has the `/login` loop of the excerpt.

## Maintenance notes

- If the proxy ever answers a request without a cookie with something other than 401 (for example a redirect for
  every request), this check must change with it.
- The check does not stop an open site; it only makes the deploy job red. The fix is in `app.env` on the server.
