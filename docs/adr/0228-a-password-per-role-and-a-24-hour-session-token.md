# 0228. A password per role and a 24-hour session token

## Status

Accepted. Applies to the public dashboard (0227). Without `CHECKY_AUTH=on` the dashboard stays open.

## Date

2026-11-28

## Context

The public dashboard must show nothing, not even a script or an image, before a login. The audience may read
everything, some people may ask questions, and the team may do everything. Asking costs money and writes to
the board, so it needs limits that hold even when someone makes many logins.

## Decision

- **Three passwords, three roles**: `read` sees every page, `ask` may also ask, `admin` may also mark a question
  as saved and sees every question. The server keeps only scrypt hashes (`CHECKY_PASSWORD_HASHES`,
  `dashboard/scripts/hash-password.mjs`).
- **Session token**: a correct password gives a JWT (HS256, `CHECKY_JWT_SECRET` of at least 32 characters)
  with the role, a random login id (`sub`), a token id and an expiry 24 hours later, in an HttpOnly, Secure,
  SameSite=Lax cookie. The check accepts only our exact header, so no other algorithm and no `alg: none`.
- **Logout** marks the token id as logged out in `CHECKY_AUTH_STATE` and clears the cookie, so a copy of the
  token stops working too.
- **Gate**: `src/proxy.ts` runs for every path, `_next/static` and public files included. Without a valid token
  a page request goes to `/login` and anything else gets 401. The login page is plain HTML with inline style,
  so it needs nothing behind the gate. The Ask action and the edge API check the token again themselves.
- **Questions of others**: typed questions and their answers are shown to the login that asked them and to
  admins; saved questions to everyone. The export loader leaves the others out for each request, so no page,
  trace or note address shows them. An error of a failed question shows details only to admins.
- **Limits**:
  - every login: 1,200 requests per minute (app); every address: 40 per second with a burst of 400 (nginx)
  - login: 20 attempts per minute per address (nginx); 20 wrong passwords per address and 200 in all
    within 10 minutes (app)
  - asking, not for admins: one question per login every 15 seconds, 8 per address per minute, 12 per minute
    and 200 per hour for all logins together, and one question at a time per repository
  - money: the gateway stops at 90 % of `CHECKY_BUDGET_ANTHROPIC_USD` (50) and `CHECKY_BUDGET_TYPESAFE_USD` (10),
    counted in the usage log on the volume

## Consequences

- A device cannot be told from a second login on it; the limits for all logins together bound what many
  logins can cost. The counters are in memory and reset on a restart; the spending limit does not.
- A venue shares one address, so the limits per address are wide.
- A question asked under one login is gone from view after logout, unless an admin saved it.
