# 0296. The deploy checks that the login gate is on

## Status

Accepted. Refines 0227 and 0228.

## Date

2026-11-28

## Context

https://checky.rocks must serve nothing before a login (0228). The gate is on only when `CHECKY_AUTH` is
exactly `on` (`dashboard/src/lib/auth.ts`). The image sets `CHECKY_AUTH=on`, but the server's `app.env` is read
after it and can override it, for example with `true`, `ON` or an `off` left from a test. Then the public
site runs as an open admin dashboard: anyone could ask paid questions, give verdicts and dismiss findings.

Nothing noticed that. The deploy script and the health check of the container only test that `/login`
answers 200, and `/login` answers 200 with the gate on or off. The smoke test in CI runs with
`CHECKY_AUTH: "off"`.

## Decision

- After `/login` answers through nginx, `deploy/checky-deploy.sh` asks for `/` without a cookie, also through
  nginx on `127.0.0.1:8090`. With the gate on, the proxy answers such a request with 401, because `curl` sends
  `Accept: */*` and only a request for an HTML page gets the redirect to `/login`.
- Any other code fails the deploy with "the dashboard answers <code> without a login after the deploy of
  <image>: check CHECKY_AUTH in app.env".

## Consequences

- Measured on a local build of the dashboard (`pnpm start`, without nginx): `/` without a cookie answered 401
  with `CHECKY_AUTH=on` and 200 without it. The loop of the script, pointed at that server, ended with exit 0
  with the gate on and exit 1 with it off.
- The containers already run when the check fails. The job turns red, but the open site stays until someone
  fixes `app.env` on the server.
- The server runs the script installed as `/usr/local/sbin/checky-deploy`, owned by root. It must be
  installed by hand; until then the deploy runs the old script.
- If the proxy ever answers a request without a cookie with something other than 401, for example a redirect
  for every request, this check must change with it.

## Alternatives rejected

- A check in CI against the public URL: Cloudflare may challenge a CI runner.
- A smoke test with the gate on: it tests the image, not the server's `app.env`, which is the risk.
