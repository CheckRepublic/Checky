import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { registerHooks } from "node:module";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";

// The app uses extensionless imports, which Node's TypeScript loader needs resolved.
registerHooks({
  resolve(specifier, context, next) {
    if (context.parentURL?.includes("/src/lib/") && specifier.startsWith("./") && !path.extname(specifier)) {
      return next(new URL(specifier + ".ts", context.parentURL).href, context);
    }
    return next(specifier, context);
  },
});

const { getDismissals, getOpenIssues, issueMarker, markedKeys, newIssueUrl, setDismissal } = await import("../src/lib/triage.ts");

const finding = {
  id: "n_1", key: "cycle:exam-->lecture", title: "Cycle exam -> lecture", rank: 3, score: 0.4213, detector: "cycle", category: "dependency_cycle",
  modules: ["exam", "lecture"], files: [], locations: [{ path: "src/A.java", start: 10, end: 12, role: "edge" }],
};

test("the marker survives a key with comment characters and is found again in a body", () => {
  const body = `Some text\n${issueMarker(finding.key)}\n${issueMarker("other key")}`;
  assert.deepEqual(markedKeys(body), [finding.key, "other key"]);
  assert.deepEqual(markedKeys("<!-- checky-finding: %E0%A4%A -->"), [], "a broken escape is skipped");
});

test("the issue form is filled with the finding and its marker", () => {
  const url = new URL(newIssueUrl("acme/app", finding, "http://localhost:3000/r/findings/n_1"));
  assert.equal(url.pathname, "/acme/app/issues/new");
  assert.equal(url.searchParams.get("title"), finding.title);
  const body = url.searchParams.get("body");
  assert.match(body, /rank 3 · score 42 of 100 · detector `cycle` · dependency cycle/);
  assert.match(body, /- `src\/A\.java` L10-12 \(edge\)/);
  assert.deepEqual(markedKeys(body), [finding.key]);
});

test("a dismissal is stored, removed, and an unreadable file is never overwritten", async () => {
  const dir = await mkdtemp(path.join(tmpdir(), "checky-triage-"));
  process.env.CHECKY_TRIAGE_FILE = path.join(dir, "triage.json");
  try {
    assert.deepEqual(getDismissals("r"), {});
    setDismissal("r", "k", { at: "2026-01-01T00:00:00Z", reason: "known" });
    setDismissal("other", "k", { at: "2026-01-02T00:00:00Z", reason: "" });
    assert.equal(getDismissals("r").k.reason, "known");
    setDismissal("r", "k", null);
    assert.deepEqual(getDismissals("r"), {});
    assert.ok(getDismissals("other").k, "other repositories keep theirs");

    await writeFile(process.env.CHECKY_TRIAGE_FILE, "{broken");
    assert.deepEqual(getDismissals("r"), {});
    assert.throws(() => setDismissal("r", "k", { at: "x", reason: "" }));
    assert.equal(await readFile(process.env.CHECKY_TRIAGE_FILE, "utf8"), "{broken");
  } finally {
    delete process.env.CHECKY_TRIAGE_FILE;
    await rm(dir, { recursive: true, force: true });
  }
});

test("the open issues answer at once with the last value and load new ones in the background", async () => {
  const realFetch = globalThis.fetch;
  const realNow = Date.now;
  let now = realNow();
  let fetches = 0;
  let items = [{ number: 1, html_url: "https://github.com/acme/swr/issues/1", title: "Cycle", body: issueMarker("key-1") }];
  globalThis.fetch = async () => {
    fetches++;
    return new Response(JSON.stringify(items), { status: 200 });
  };
  Date.now = () => now;
  try {
    const first = await getOpenIssues("acme/swr");
    assert.equal(fetches, 1);
    assert.equal(first.byKey.get("key-1").length, 1);
    await getOpenIssues("acme/swr");
    assert.equal(fetches, 1, "a second call within the TTL makes no new fetch");

    items = [];
    now += 6 * 60_000;
    const stale = await getOpenIssues("acme/swr");
    assert.equal(stale.byKey.get("key-1").length, 1, "an old value is returned at once");
    assert.equal(fetches, 2, "one load starts in the background");
    await getOpenIssues("acme/swr");
    assert.equal(fetches, 2, "a call during that load starts no other");

    await new Promise((resolve) => setTimeout(resolve, 0));
    const fresh = await getOpenIssues("acme/swr");
    assert.equal(fresh.byKey.size, 0, "the background load replaced the value");
    assert.equal(fetches, 2);
  } finally {
    globalThis.fetch = realFetch;
    Date.now = realNow;
  }
});
