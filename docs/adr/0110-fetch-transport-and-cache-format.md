# 0110. Fetch uses `gh api` or plain HTTPS and writes JSON lines in the shape of the schemas

## Status

Accepted

## Date

2026-11-28

## Context

`checky fetch` must read the GitHub REST API for three public repos. The feeders must not know anything about
the API. The machine of the team has a logged-in `gh`, a laptop of a juror may not. Tests must run without a network.

## Decision

- One small seam: `Transport.get(path, params) -> Response(status, headers, data)`. There are two versions:
  `GhTransport` (runs `gh api -i`, reads the status line, headers and body from its output) and `HttpTransport`
  (httpx, with `GITHUB_TOKEN` when set, anonymous otherwise). `make_transport()` takes `gh` when it is installed and
  `gh auth status` succeeds, else HTTPS. Tests pass a fake transport; the command line test replaces `make_transport`.
- We page ourselves (`per_page=100`, `page=N`) and stop at the first short page. We do not read the `Link` header.
- The cache rows are not the raw API answers. They carry exactly the fields of `GithubItem`, `CiRun` and
  `DeployEvent` (plus `merge_commit_sha` and, for releases, the raw `target`), keys sorted. The feeders have one
  reader, and a refetch of unchanged data gives byte-identical files, so the `fingerprint()` of the feeders stays the same.
- Files are written as temp file plus `os.replace`.

## Consequences

- `gh` is the preferred path because it brings the limit of a logged in user (5000 requests per hour in the `x-ratelimit-limit` header we saw). Without it, the
  anonymous limit is lower (not measured here) and a big repo can hit it; the command then stops and says so (see 0111).
- The raw API answer is not kept. If a field is needed later, the fetch must run again.
- Only the public repo name is sent. The token of `gh` or `GITHUB_TOKEN` is used only for the `Authorization` header.

## Alternatives rejected

- `gh api --paginate`: reads every page, so the walk could not stop at a date (not tried).
- A GitHub client library: one more dependency for six GET requests.
- Keeping raw JSON and converting in the feeder: bigger files, and fields that change without a real change (such as the
  update time) would change the fingerprint.
