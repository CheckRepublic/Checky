# Plan 007: A wrong password no longer blocks every page of the server

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 7af20e9..HEAD -- dashboard/src/lib/auth.ts dashboard/src/app/login/route.ts dashboard/scripts/auth.test.mjs`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P2 (before the submission if time allows)
- **Effort**: S
- **Risk**: LOW (same hash format, same answers)
- **Depends on**: none
- **Category**: security (availability)
- **Planned at**: commit `7af20e9`, 2026-11-28

## Why this matters

Every login try runs `scryptSync` once per role (3 hashes, N=32768, r=8) on the one JavaScript thread of the
Next.js server. Measured on 2026-11-28 inside the live `app` container: **313 ms per try** (122 ms on a recent
Mac). During that time the server answers no page, no API call and no question, for every visitor. nginx lets
20 login posts per address through at once (`deploy/nginx.conf`, zone `login`, `burst=20 nodelay`) and the app
allows 30 failures per address and 300 in all per 2 minutes. So a few addresses that send wrong passwords can
stall the public site for seconds at a time, without any login. The fix: hash off the main thread, and allow
only two checks at once.

## Current state

- `dashboard/src/lib/auth.ts:1` imports `scryptSync`; `auth.ts:104-119`:
  ```ts
  function matches(password: string, hash: string): boolean {
    const [scheme, n, r, p, salt, key] = hash.split("$");
    if (scheme !== "scrypt" || !salt || !key) return false;
    const want = Buffer.from(key, "base64url");
    const got = scryptSync(password, Buffer.from(salt, "base64url"), want.length, { N: Number(n), r: Number(r), p: Number(p), maxmem: 256 * 1024 * 1024 });
    return timingSafeEqual(got, want);
  }

  /** The role whose password this is, or null. Every hash is checked, so the time does not tell which role matched. */
  export function roleForPassword(password: string): Role | null {
    if (password.length === 0 || password.length > 200) return null;
    let found: Role | null = null;
    for (const { role, hash } of roleHashes()) {
      if (matches(password, hash) && found === null) found = role;
    }
    return found;
  }
  ```
- The only caller is `dashboard/src/app/login/route.ts:49` (`const role = roleForPassword(password);` inside
  `export async function POST`). Before it, the route refuses with 429 when an address or all addresses are over
  their failure limit; after it, a wrong password counts one failure (`hit(...)`).
- `auth.ts` is also used by `src/proxy.ts` (token checks only). Keep it free of Next.js imports: Node built-ins only.
- Tests: `dashboard/scripts/auth.test.mjs` (`pnpm test:auth`) imports `../src/lib/auth.ts` and checks
  `auth.roleForPassword(...)` in `test("each password gives its role, a wrong one none", ...)` (lines 24-30),
  with test hashes of N=1024.

## Commands you will need

| Purpose | Command (in `dashboard/`) | Expected on success |
|---|---|---|
| Install | `pnpm install --frozen-lockfile` | exit 0 |
| Auth tests | `pnpm test:auth` | `ℹ fail 0` |
| Lint, types | `pnpm lint && pnpm typecheck` | exit 0 |
| Build | `pnpm build` | exit 0 |

## Scope

**In scope**: `dashboard/src/lib/auth.ts`, `dashboard/src/app/login/route.ts`, `dashboard/scripts/auth.test.mjs`.

**Out of scope**: the hash format and `scripts/hash-password.mjs`, `deploy/nginx.conf`, the failure limits of
the route (ADR 0228 settles the lock-out).

## Git workflow

- Branch `fix/async-password-check` from the latest `origin/main`. Commit message, for example:
  `fix(login): check the password off the main thread, two at a time`.
- Push and open a PR. **Do NOT merge** without the maintainer (a merge deploys and restarts the watcher).

## Steps

### Step 1: Hash asynchronously, two checks at a time

In `dashboard/src/lib/auth.ts`:

1. In the `node:crypto` import, add `scrypt` and the type `ScryptOptions`; remove `scryptSync` only if nothing
   else in the file uses it (search the file). Do **not** use `promisify(scrypt)`: its type drops the overload
   with an options argument, so a call with N, r, p and maxmem fails `pnpm typecheck`. Add this wrapper instead:
   ```ts
   const scryptAsync = (password: string, salt: Buffer, length: number, options: ScryptOptions) =>
     new Promise<Buffer>((resolve, reject) =>
       scrypt(password, salt, length, options, (error, key) => (error ? reject(error) : resolve(key))));
   ```
2. Make `matches` async: `async function matches(password: string, hash: string): Promise<boolean>`, with
   `const got = await scryptAsync(password, Buffer.from(salt, "base64url"), want.length, { N: Number(n), r: Number(r), p: Number(p), maxmem: 256 * 1024 * 1024 });`
   and the same `timingSafeEqual(got, want)`.
3. Replace `roleForPassword` with:

```ts
/** At most this many password checks run at once: each one takes a thread of the pool that file reads need too. */
const MAX_CHECKS = 2;
let checking = 0;

/**
 * The role whose password this is, null for a wrong one, or "busy" when MAX_CHECKS checks already run.
 * Every hash is checked, so the time does not tell which role matched. The hashing runs off the main thread.
 */
export async function checkPassword(password: string): Promise<Role | null | "busy"> {
  if (password.length === 0 || password.length > 200) return null;
  if (checking >= MAX_CHECKS) return "busy";
  checking += 1;
  try {
    let found: Role | null = null;
    for (const { role, hash } of roleHashes()) {
      if ((await matches(password, hash)) && found === null) found = role;
    }
    return found;
  } finally {
    checking -= 1;
  }
}
```

Remove the old `roleForPassword` (it has no other caller; check with `grep -rn roleForPassword dashboard/src`).

**Verify**: `pnpm lint && pnpm typecheck` → it fails only at `src/app/login/route.ts` (fixed in step 2).

### Step 2: Use it in the login route

In `dashboard/src/app/login/route.ts`, import `checkPassword` instead of `roleForPassword`, and replace the
`const role = roleForPassword(password);` block with:

```ts
  const role = await checkPassword(password);
  if (role === "busy") return page("Too many logins at the same moment. Try again in a few seconds.", 429, "limit");
  if (!role) {
    hit(`loginfail:${ip}`, FAILS_PER_IP, WINDOW_MS);
    hit("loginfail:all", FAILS_ALL, WINDOW_MS);
    return page("Wrong password.", 401, "wrong");
  }
```

A "busy" answer does not count as a failure.

**Verify**: `pnpm lint && pnpm typecheck` → exit 0.

### Step 3: Tests

In `dashboard/scripts/auth.test.mjs`, change the test "each password gives its role, a wrong one none" to an
`async` test that `await`s `auth.checkPassword(...)` with the same five cases. Add:

```js
test("at most two password checks run at once, and a check does not block the thread", async () => {
  const pending = [auth.checkPassword("read-password-1"), auth.checkPassword("ask-password-22"), auth.checkPassword("admin-password-333")];
  assert.ok(pending[0] instanceof Promise);
  assert.deepEqual(await Promise.all(pending), ["read", "ask", "busy"]);
  assert.equal(await auth.checkPassword("admin-password-333"), "admin"); // free again
});
```

**Verify**: `pnpm test:auth` → `ℹ fail 0`.

### Step 4: Build

**Verify**: `pnpm build` → exit 0.

## Test plan

- Changed: the role test is async.
- New: the concurrency test above.
- Manual (optional, needs the local login of the README): one wrong password while another tab loads a page;
  the page does not wait for the check.

## Done criteria

- [ ] `pnpm lint && pnpm typecheck && pnpm test:auth && pnpm build` exit 0 (in `dashboard/`)
- [ ] `grep -n "scryptSync(" dashboard/src/lib/auth.ts` → no match
- [ ] `grep -rn "roleForPassword" dashboard/src dashboard/scripts` → no match
- [ ] `git status` shows only in-scope files
- [ ] `plans/README.md` status row updated

## STOP conditions

- `roleForPassword` has another caller than the login route.
- The concurrency test sees all three checks succeed (the counter does not work as described). Report it; do
  not raise `MAX_CHECKS` to make it pass.

## Maintenance notes

- `MAX_CHECKS = 2` leaves two of the four default libuv threads for file reads (`src/lib/board.ts` reads and
  unzips the export through them). If `UV_THREADPOOL_SIZE` is raised, this number can grow.
- A real burst of logins at a venue gets "Too many logins at the same moment" for a second; that is the price
  of keeping the pages fast.
