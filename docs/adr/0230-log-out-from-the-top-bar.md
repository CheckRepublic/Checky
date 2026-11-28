# 0230. Log out from the top bar

## Status

Accepted. Refines 0228.

## Date

2026-11-28

## Context

The logout button sat at the bottom of the side bar. The side bar exists only on the pages of a repo, so the
start page with the list of repositories had no way to log out, and on a repo page the button was easy to miss.

## Decision

The top bar, which every page shows, carries the login: the label "Logged in", the role, and the button
"Log out". The button posts to `/logout` as before. The side bar no longer shows the login. On narrow
screens the login wraps into its own row of the top bar.

## Consequences

- Logout works from every page, the start page and the not-found page included.
- The top bar reads the session cookie on every page. All pages are rendered per request already.

## Alternatives rejected

- Keep the button in the side bar and add a second one to the start page: two places for one action.
