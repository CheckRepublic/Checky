# Plan 010: The findings page does not wait for GitHub, and a login's note index is built once per request

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 7af20e9..HEAD -- dashboard/src/lib/triage.ts dashboard/src/lib/board.ts dashboard/scripts/triage.test.mjs`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P2 (after the submission is fine)
- **Effort**: S
- **Risk**: LOW–MED (part B touches the privacy filter; it must stay per login)
- **Depends on**: none
- **Category**: perf
- **Planned at**: commit `7af20e9`, 2026-11-28

## Why this matters

**A. GitHub.** The findings page, the finding page and answer views show open GitHub issues that carry a Checky
marker. `getOpenIssues` caches them for one minute; after that, the next visitor's page waits for up to 5
GitHub requests in a row, each with a 3 s timeout (worst case about 15 s), before it renders. Without a
`GITHUB_TOKEN` the anonymous limit is 60 requests per hour per address, which these reloads use up.

**B. The note index per login.** On the public site the login is on, and the jury logs in with the `read` or
`ask` password, not as admin. For those logins `getNoteIndex` builds a new filtered copy of all notes (10,618 on
Artemis) on every call, and `getRelations` rebuilds the relation index (16,065 relations) on every call. The start
page calls `getNoteIndex` at least 5 times per render, the findings page builds its finding index 3 times, and
caches keyed by the index object (`WeakMap`s in `src/lib/findings.ts` and `src/lib/board.ts`) miss every time,
because each call returns a new `Map`. Building the filtered copy once per request fixes this without sharing
anything between logins.

## Current state

- `dashboard/src/lib/triage.ts:121-162`:
  ```ts
  const GITHUB_NAME = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/;
  const TTL_MS = 60_000;
  const MAX_PAGES = 5;
  const cache = new Map<string, { at: number; value: Promise<OpenIssues> }>();
  ...
  /** Open issues with a Checky marker, cached for a minute per repository. */
  export function getOpenIssues(github: string | undefined): Promise<OpenIssues> {
    if (!github || !GITHUB_NAME.test(github)) return Promise.resolve({ byKey: new Map(), error: null });
    const hit = cache.get(github);
    if (hit && Date.now() - hit.at < TTL_MS) return hit.value;
    const value = loadOpenIssues(github);
    cache.set(github, { at: Date.now(), value });
    return value;
  }
  ```
  `loadOpenIssues(github)` uses the global `fetch` and returns `{ byKey, error }`; `error` is `null` on success.
  Callers: `src/app/[repo]/findings/page.tsx:93` (`const issues = await getOpenIssues(manifest?.github);`),
  `src/app/[repo]/findings/[id]/Triage.tsx:23`, `src/components/views/FindingList.tsx:201`.
- `dashboard/src/lib/board.ts:475-486` and `586-597`:
  ```ts
  /** All notes of a repo by id that the viewer of this request may see. */
  export async function getNoteIndex(repo: string): Promise<Map<string, Note>> {
    const index = await loadNoteIndex(repo);
    const viewer = await restrictedViewer();
    if (viewer === undefined) return index;
    const questions = byId(index.values());
    const visible = new Map<string, Note>();
    for (const [id, note] of index) if (visibleNote(viewer, note, questions)) visible.set(id, redacted(note));
    return visible;
  }
  ...
  export async function getRelations(repo: string): Promise<RelationIndex> {
    const relations = await loadRelations(repo);
    const viewer = await restrictedViewer();
    if (viewer === undefined) return relations;
    const [all, visible] = await Promise.all([loadNoteIndex(repo), getNoteIndex(repo)]);
    const shown = (id: string) => { ... };
    return buildRelationIndex(relations.all.filter((relation) => shown(relation.from) && shown(relation.to)));
  }
  ```
  `loadNoteIndex(repo)` returns the same `Map` object while the export files are unchanged (`indexCache`), and
  `loadRelations(repo)` the same `RelationIndex` object (`relationCache`). `restrictedViewer()` returns `undefined`
  when login is off or for an admin, else the viewer of this request. `board.ts` starts with `import "server-only";`.
- React's `cache(fn)` memoizes per server request in Server Components; outside a request it calls `fn` every
  time. One request has one login, so a memo per request cannot show one login's notes to another.
- Tests: `dashboard/scripts/triage.test.mjs` (`pnpm test:triage`, run with `--conditions=react-server`) imports
  from `../src/lib/triage.ts` through a `registerHooks` resolver; it does not test `getOpenIssues` yet.

## Commands you will need

| Purpose | Command (in `dashboard/`) | Expected on success |
|---|---|---|
| Install | `pnpm install --frozen-lockfile` | exit 0 |
| Lint, types | `pnpm lint && pnpm typecheck` | exit 0 |
| Tests | `pnpm test:triage && pnpm test:findings` (and `pnpm test` if plan 003 landed) | `ℹ fail 0` |
| Build, ask test | `pnpm build && pnpm exec node --experimental-strip-types --test scripts/test-ask.mjs` | `ℹ fail 0` |

## Scope

**In scope**: `dashboard/src/lib/triage.ts` (`TTL_MS`, `cache`, `getOpenIssues`), `dashboard/src/lib/board.ts`
(`getNoteIndex`, `getRelations`, one new import), `dashboard/scripts/triage.test.mjs`.

**Out of scope**: `loadOpenIssues`, `visibleNote`, `mayAsk`, `redacted`, the pages, `src/lib/auth.ts`.

## Git workflow

- Branch `perf/findings-page` from the latest `origin/main`. Two commits, for example
  `perf(dashboard): show the last GitHub issues at once and load new ones in the background` and
  `perf(dashboard): build a login's note index once per request`.
- Push and open a PR. **Do NOT merge** without the maintainer (a merge deploys and restarts the watcher).

## Steps

### Step 1 (A): Stale-while-revalidate for the open issues

In `dashboard/src/lib/triage.ts` set `const TTL_MS = 5 * 60_000;`, change the cache entry type to
`{ at: number; value: Promise<OpenIssues>; refreshing: boolean }`, and replace `getOpenIssues` with:

```ts
/**
 * Open issues with a Checky marker per repository. The first call waits for GitHub. Later calls answer at once
 * with the last value; when it is older than TTL_MS, one load in the background replaces it. A failed load keeps
 * the last value and is tried again after another TTL_MS.
 */
export function getOpenIssues(github: string | undefined): Promise<OpenIssues> {
  if (!github || !GITHUB_NAME.test(github)) return Promise.resolve({ byKey: new Map(), error: null });
  const hit = cache.get(github);
  if (!hit) {
    const value = loadOpenIssues(github);
    cache.set(github, { at: Date.now(), value, refreshing: false });
    return value;
  }
  if (Date.now() - hit.at >= TTL_MS && !hit.refreshing) {
    hit.refreshing = true;
    void loadOpenIssues(github).then((value) => {
      if (value.error === null) cache.set(github, { at: Date.now(), value: Promise.resolve(value), refreshing: false });
      else Object.assign(hit, { at: Date.now(), refreshing: false });
    });
  }
  return hit.value;
}
```

**Verify**: `pnpm lint && pnpm typecheck` → exit 0.

### Step 2 (A): Tests for the issue cache

In `dashboard/scripts/triage.test.mjs`, add `getOpenIssues` to the import list and add a test that stubs
`globalThis.fetch` and `Date.now` (restore both at the end). Use a repo name that no other test uses, for
example `"acme/swr"`. The stub fetch counts calls and returns `new Response(JSON.stringify(items), { status: 200 })`
where `items` is an array of 0–1 issues whose `body` holds `issueMarker("key-1")` (already exported). Assert:

1. The first `await getOpenIssues("acme/swr")` makes 1 fetch and its `byKey.get("key-1")` has 1 issue.
2. A second call at the same time makes no new fetch.
3. After moving `Date.now` 6 minutes ahead, a call returns the old value at once and makes exactly 1 new fetch;
   a call right after makes no further fetch.
4. After `await new Promise((r) => setTimeout(r, 0))` (let the background load finish), a call returns the new
   value (for example the stub now returns 0 issues, so `byKey.size === 0`).

**Verify**: `pnpm test:triage` → `ℹ fail 0`, one more test than before (3 at planning time).

### Step 3 (B): One filtered index per request

In `dashboard/src/lib/board.ts`, add `import { cache } from "react";` and two memos next to `indexCache`:

```ts
// One login per request: the index and the relations this login may see are cut once per request and reused
// by every call in it, so the caches keyed by the index (findings, level counts) hit. Outside a request React's
// cache does not memoize, which is still correct.
const visibleIndexes = cache(() => new WeakMap<Map<string, Note>, Map<string, Note>>());
const visibleRelations = cache(() => new WeakMap<RelationIndex, RelationIndex>());
```

In `getNoteIndex`, after `if (viewer === undefined) return index;`:

```ts
  const memo = visibleIndexes();
  const hit = memo.get(index);
  if (hit) return hit;
  ...build `visible` as now...
  memo.set(index, visible);
  return visible;
```

In `getRelations`, after `if (viewer === undefined) return relations;`, the same with `visibleRelations()` keyed
by `relations` (the loaded `RelationIndex`), storing the filtered `buildRelationIndex(...)` result.

**Verify**: `pnpm lint && pnpm typecheck && pnpm test:findings && pnpm test:triage` → exit 0, `ℹ fail 0`.

### Step 4 (B): Check the login path by hand

The automatic tests run with login off and do not reach the new code. After `pnpm build`:

1. Start with login on, as in the README ("To try the login locally"), on the sample data:
   `H=$(printf %s "local-test-password-1" | node scripts/hash-password.mjs)` and
   `CHECKY_AUTH=on CHECKY_COOKIE_SECURE=off CHECKY_JWT_SECRET=$(printf 'x%.0s' $(seq 1 40)) CHECKY_PASSWORD_HASHES="read:$H,ask:$H,admin:$H" CHECKY_RESULTS_DIR=./sample-results PORT=3124 pnpm start &`
   (the roles are checked in the order read, ask, admin and the first match wins, so this password logs in as `read`).
2. `curl -s -c /tmp/jar -o /dev/null -w '%{http_code}\n' -d password=local-test-password-1 http://127.0.0.1:3124/login` → `303`.
3. For each of `/sample`, `/sample/findings`, `/sample/ask`, `/sample/runs`:
   `curl -s -b /tmp/jar -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3124<path>` → `200`.
4. Stop the server.

If the sample repo has another name, take it from `http://127.0.0.1:3124/` (logged in).

**Verify**: all four pages answer `200` for the `read` login. Put the codes into the PR text.

### Step 5: Full check

**Verify**: `pnpm lint && pnpm typecheck && pnpm build` → exit 0, and the ask regression test → `ℹ fail 0`.

## Test plan

- New: the cache test of step 2.
- Manual: the login path of step 4.
- Existing: `test:findings`, `test:triage`, the ask regression test.

## Done criteria

- [ ] `pnpm lint && pnpm typecheck && pnpm build` exit 0
- [ ] `pnpm test:triage` and `pnpm test:findings` → `ℹ fail 0`
- [ ] `grep -n "refreshing" dashboard/src/lib/triage.ts` → at least 3 matches
- [ ] `grep -n "visibleIndexes\|visibleRelations" dashboard/src/lib/board.ts` → at least 4 matches
- [ ] Step 4 gave `200` for the four pages (in the PR text)
- [ ] `git status` shows only in-scope files
- [ ] `plans/README.md` status row updated

## STOP conditions

- `import { cache } from "react"` fails in a node test run with `--conditions=react-server`, or the build warns
  that `cache` is not available in `board.ts`. Report it; do not replace it with a module-level cache that is
  shared across requests (that would mix logins).
- Any page in step 4 answers something other than `200`.

## Maintenance notes

- The memo of part B is per request only. A cache shared across requests would need the login (`sub`, role) and
  the auth-state file in its key; do not add one without a test of who sees what.
- Part A: a GitHub outage now shows the last known issues for up to another TTL instead of an error at once.
