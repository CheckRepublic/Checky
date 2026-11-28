import assert from "node:assert/strict";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { registerHooks } from "node:module";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

// The app uses extensionless imports, which Node's TypeScript loader needs resolved.
registerHooks({
  resolve(specifier, context, next) {
    if (context.parentURL?.includes("/src/lib/") && specifier.startsWith("./") && !path.extname(specifier)) {
      return next(new URL(specifier + ".ts", context.parentURL).href, context);
    }
    return next(specifier, context);
  },
});

const { getOrg, listOrgs, orgsOf } = await import("../src/lib/org.ts");
const { listRepos } = await import("../src/lib/board.ts");
const { getFindings } = await import("../src/lib/findings.ts");
const { countValues, filterFindings, interleaveFindings, monthsBehind, neighbours, newerThanRollup, newestHead, normaliseOrg, orderRepoBlocks, parseRepoSort, sortOrgRepos } = await import(
  "../src/lib/orgModel.ts"
);
const { findingFromOrgHref, orgFindingsHref, parseOrgFindingsFrom } = await import("../src/lib/links.ts");

const here = path.dirname(fileURLToPath(import.meta.url));
const sampleResults = path.resolve(here, "../sample-results");

/** Points the readers at a folder of the test for the time of one test. */
function pointAt(t, dir) {
  const previous = process.env.CHECKY_RESULTS_DIR;
  process.env.CHECKY_RESULTS_DIR = dir;
  t.after(() => {
    if (previous === undefined) delete process.env.CHECKY_RESULTS_DIR;
    else process.env.CHECKY_RESULTS_DIR = previous;
  });
}

async function fixture(t, files) {
  const dir = await mkdtemp(path.join(tmpdir(), "checky-org-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  for (const [name, value] of Object.entries(files)) {
    await mkdir(path.dirname(path.join(dir, name)), { recursive: true });
    await writeFile(path.join(dir, name), typeof value === "string" ? value : JSON.stringify(value));
  }
  pointAt(t, dir);
  return dir;
}

const finding = (id, rank, score, detector = "cycle.module", category = "architecture") => ({ id, key: `${detector}:${id}`, rank, score, title: `Finding ${id}`, detector, category, modules: ["a"] });
const repo = (name, top, extra = {}) => ({ name, display_name: name.toUpperCase(), github: `example/${name}`, source: "file", status: "ok", top_findings: top, ...extra });

test("an export without orgs has none, and a repo named org is not listed", async (t) => {
  await fixture(t, {
    "index.json": { repos: [{ name: "shop" }, { name: "org" }] },
  });
  assert.deepEqual(await listOrgs(), []);
  assert.deepEqual(await orgsOf("shop"), []);
  assert.equal(await getOrg("acme"), null);
  assert.deepEqual((await listRepos()).map((entry) => entry.name), ["shop"]);
});

test("an org of the index without its file, and an unsafe name, give no rollup", async (t) => {
  await fixture(t, {
    "index.json": { repos: [{ name: "shop" }], orgs: [{ name: "acme", display_name: "Acme", github: null, repos: ["shop"] }, { name: "../x", repos: [] }] },
  });
  assert.deepEqual((await listOrgs()).map((org) => org.name), ["acme"]);
  assert.deepEqual((await orgsOf("shop")).map((org) => org.name), ["acme"]);
  assert.equal(await getOrg("acme"), null, "the file is missing");
  assert.equal(await getOrg("../x"), null);
  assert.equal(await getOrg(".."), null);
});

test("getOrg fills what a rollup leaves out and blanks a repo that was not read", async (t) => {
  await fixture(t, {
    "index.json": { repos: [{ name: "shop" }], orgs: [{ name: "acme", display_name: "Acme Corp", github: "acme-corp", repos: ["shop", "store"] }] },
    "_orgs/acme.json": {
      org: "acme",
      display_name: "Acme",
      generated_at: "2026-11-28T12:00:00Z",
      repos: [
        repo("shop", [finding("b", 2, 0.2), finding("a", 1, 0.5), { id: "broken" }], { metrics: { "repo.loc": 1200 }, findings: { ranked: 2, at_cap: ["duplicates"] }, usage: { cost_usd: 0.5 } }),
        { name: "store", status: "failed", error: "board is locked", head: { label: "head" } },
        { name: "" },
      ],
      graph: { edges: [{ src: "store", dst: "shop", kind: "java_import", weight: 3, samples: [{ file: "A.java", line: 5, name: "x.Y" }, { line: 2 }] }] },
    },
  });
  const org = await getOrg("acme");
  assert.ok(org);
  assert.equal(org.display_name, "Acme Corp", "index.json names the org");
  assert.equal(org.github, "acme-corp");
  assert.deepEqual(org.repos.map((entry) => entry.name), ["shop", "store"]);
  const [shop, store] = org.repos;
  assert.deepEqual(shop.top_findings.map((entry) => entry.id), ["a", "b"], "sorted by rank, a finding without rank is dropped");
  assert.deepEqual(shop.findings.at_cap, ["duplicates"]);
  assert.deepEqual(shop.findings.by_detector, {});
  assert.equal(shop.links.depends_on, 0);
  assert.equal(store.status, "failed");
  assert.equal(store.error, "board is locked");
  assert.equal(store.head, null, "a repo that was not read has no head");
  assert.equal(store.display_name, "store");
  // without totals and nodes in the file they are computed from the repos
  assert.deepEqual(org.totals, { repos: 2, failed: 1, ranked: 2, loc: 1200, cost_usd: 0.5, edges: 1 });
  assert.deepEqual(org.graph.nodes, [
    { repo: "shop", loc: 1200, findings: 2 },
    { repo: "store", loc: 0, findings: 0 },
  ]);
  assert.deepEqual(org.graph.edges[0].samples, [{ file: "A.java", line: 5, name: "x.Y" }]);
  assert.equal(org.graph.edges[0].test_only, false);
});

test("normaliseOrg refuses what is not an org file", () => {
  assert.equal(normaliseOrg(null, "acme"), null);
  assert.equal(normaliseOrg([], "acme"), null);
  assert.equal(normaliseOrg({}, "acme")?.repos.length, 0);
});

test("findings are taken in turns by rank, ties by repo name and never by score", () => {
  const repos = normaliseOrg(
    {
      repos: [
        repo("zeta", [finding("z1", 1, 0.9), finding("z2", 2, 0.1)]),
        repo("alpha", [finding("a1", 1, 0.3), finding("a2", 2, 0.1), finding("a3", 3, 0.05)]),
        repo("beta", [finding("b1", 1, 0.3)]),
      ],
    },
    "acme",
  ).repos;
  const order = interleaveFindings(repos).map((row) => row.finding.id);
  assert.deepEqual(order, ["a1", "b1", "z1", "a2", "z2", "a3"]);
  // zeta's higher score does not move it ahead: scores are not compared across repos
  assert.ok(order.indexOf("z1") > order.indexOf("a1"));
  assert.ok(order.indexOf("z2") > order.indexOf("b1"));
});

test("the filters combine, and a skipped filter counts the options of that filter", () => {
  const rows = interleaveFindings(
    normaliseOrg(
      {
        repos: [
          repo("shop", [finding("s1", 1, 0.5, "cycle.module", "architecture"), finding("s2", 2, 0.4, "duplicates", "change_risk")]),
          repo("store", [finding("t1", 1, 0.6, "duplicates", "change_risk")]),
        ],
      },
      "acme",
    ).repos,
  );
  assert.deepEqual(filterFindings(rows, { detector: "duplicates" }).map((row) => row.finding.id), ["t1", "s2"]);
  assert.deepEqual(filterFindings(rows, { detector: "duplicates", repo: "shop" }).map((row) => row.finding.id), ["s2"]);
  assert.deepEqual(filterFindings(rows, { detector: "", category: "" }).length, 3);
  assert.deepEqual(filterFindings(rows, { repo: "shop", detector: "duplicates" }, "detector").map((row) => row.finding.id), ["s1", "s2"]);
  assert.deepEqual(countValues(rows, "repo"), [
    ["shop", 2],
    ["store", 1],
  ]);
});

test("a repo export written after the rollup is flagged", () => {
  const [shop] = normaliseOrg({ repos: [repo("shop", [], { source_generated_at: "2026-11-28T10:00:00Z" })] }, "acme").repos;
  assert.equal(newerThanRollup(shop, "2026-11-28T11:00:00Z"), true);
  assert.equal(newerThanRollup(shop, "2026-11-28T10:00:00Z"), false);
  assert.equal(newerThanRollup(shop, null), false);
});

test("the sample org file agrees with the repo pages", async (t) => {
  pointAt(t, sampleResults);
  const raw = JSON.parse(await readFile(path.join(sampleResults, "_orgs", "sample-org.json"), "utf8"));
  const org = await getOrg("sample-org");
  assert.ok(org);
  assert.deepEqual((await orgsOf("sample")).map((entry) => entry.name), ["sample-org"]);
  for (const member of org.repos) {
    const { ranked } = await getFindings(member.name);
    assert.equal(member.findings.ranked, ranked.length, `${member.name}: findings.ranked`);
    assert.deepEqual(
      member.top_findings.map((entry) => entry.id),
      ranked.slice(0, 20).map((entry) => entry.id),
      `${member.name}: top findings`,
    );
  }
  const edge = org.graph.edges.find((entry) => entry.src === "sample-b" && entry.dst === "sample");
  assert.ok(edge, "sample-b uses sample");
  assert.ok(edge.samples.length > 0 && edge.samples.length <= 5);
  const sorted = [...edge.samples].sort((a, b) => a.file.localeCompare(b.file) || a.line - b.line);
  assert.deepEqual(edge.samples, sorted, "samples sorted by file then line");
  assert.equal(raw.totals.edges, raw.graph.edges.length);
});

const links = (used_by, depends_on = 0) => ({ links: { used_by, depends_on } });

test("repo blocks start with the repos others use, then the ones with more findings, failed ones last", () => {
  const repos = normaliseOrg(
    {
      repos: [
        repo("zeta", [], { ...links(0), findings: { ranked: 30 } }),
        repo("alpha", [], { ...links(2), findings: { ranked: 1 } }),
        repo("beta", [], { ...links(2), findings: { ranked: 5 } }),
        { name: "broken", status: "failed", error: "x" },
        repo("gamma", [], { ...links(0), findings: { ranked: 30 } }),
      ],
    },
    "acme",
  ).repos;
  assert.deepEqual(orderRepoBlocks(repos).map((entry) => entry.name), ["beta", "alpha", "gamma", "zeta", "broken"]);
});

test("the overview sorts by a known column and keeps repos without data at the end", () => {
  assert.equal(parseRepoSort("lines"), "lines");
  assert.equal(parseRepoSort("evil"), "used");
  assert.equal(parseRepoSort(undefined), "used");
  const repos = normaliseOrg(
    {
      repos: [
        repo("big", [], { ...links(0), findings: { ranked: 2 }, metrics: { "repo.loc": 9000 }, display_name: "Big" }),
        repo("core", [], { ...links(3), findings: { ranked: 1 }, metrics: { "repo.loc": 100 }, display_name: "core" }),
        { name: "aaa", status: "missing" },
        repo("api", [], { ...links(3), findings: { ranked: 7 }, display_name: "Api" }),
      ],
    },
    "acme",
  ).repos;
  const names = (sort) => sortOrgRepos(repos, sort).map((entry) => entry.name);
  assert.deepEqual(names("used"), ["api", "core", "big", "aaa"]);
  assert.deepEqual(names("findings"), ["api", "big", "core", "aaa"]);
  assert.deepEqual(names("lines"), ["big", "core", "api", "aaa"]);
  assert.deepEqual(names("name"), ["api", "big", "core", "aaa"], "by display name, ignoring case; the missing repo stays last");
});

test("a latest snapshot more than 90 days behind the newest one is flagged in months", () => {
  const repos = normaliseOrg(
    {
      repos: [
        repo("old", [], { head: { label: "head", commit: "a", date: "2025-05-05T10:00:00Z", frame: "f" } }),
        repo("new", [], { head: { label: "head", commit: "b", date: "2026-10-05T10:00:00Z", frame: "f" } }),
        { name: "gone", status: "failed" },
      ],
    },
    "acme",
  ).repos;
  const newest = newestHead(repos);
  assert.equal(newest, "2026-10-05T10:00:00Z");
  assert.equal(monthsBehind(repos[0].head.date, newest), 17);
  assert.equal(monthsBehind(repos[1].head.date, newest), null);
  assert.equal(monthsBehind("2026-07-08", "2026-10-05"), null, "89 days is not stale");
  assert.equal(monthsBehind("2026-07-01", "2026-10-05"), 3);
  assert.equal(monthsBehind(null, newest), null);
  assert.equal(newestHead([]), null);
});

test("neighbours lists each other repo once, whatever the kinds of link", () => {
  const edges = [
    { src: "web", dst: "shop", kind: "java_import" },
    { src: "web", dst: "shop", kind: "maven_dependency" },
    { src: "shop", dst: "billing", kind: "java_import" },
    { src: "admin", dst: "shop", kind: "npm_import" },
  ];
  assert.deepEqual(neighbours(edges, "shop"), { uses: ["billing"], usedBy: ["admin", "web"] });
  assert.deepEqual(neighbours(edges, "billing"), { uses: [], usedBy: ["shop"] });
});

test("the from param of a finding leads only back to the list of a known org", () => {
  const href = findingFromOrgHref("shop", "n_1", "acme", { view: "turns", detector: "hotspot", repo: "shop" });
  assert.equal(href, "/shop/findings/n_1?from=acme%3Fview%3Dturns%26repo%3Dshop%26detector%3Dhotspot");
  const from = new URL(href, "http://x").searchParams.get("from");
  const parsed = parseOrgFindingsFrom(from, ["acme"]);
  assert.deepEqual(parsed, { org: "acme", params: { view: "turns", repo: "shop", detector: "hotspot" } });
  assert.equal(orgFindingsHref(parsed.org, parsed.params), "/org/acme/findings?view=turns&repo=shop&detector=hotspot");
  assert.deepEqual(parseOrgFindingsFrom("acme", ["acme"]), { org: "acme", params: {} });
  // unknown or crafted values give no breadcrumb at all
  assert.equal(parseOrgFindingsFrom("other", ["acme"]), null);
  assert.equal(parseOrgFindingsFrom("//evil.example", ["acme"]), null);
  assert.equal(parseOrgFindingsFrom("https://evil.example/?x=1", ["acme"]), null);
  assert.equal(parseOrgFindingsFrom("../acme", ["acme", "../acme"]), null);
  assert.equal(parseOrgFindingsFrom("", ["acme"]), null);
  assert.equal(parseOrgFindingsFrom(undefined, ["acme"]), null);
  // unknown params are dropped, view keeps only its one value, an overlong value is dropped
  assert.deepEqual(parseOrgFindingsFrom(`acme?next=https://evil.example&view=all&category=${"x".repeat(300)}&repo=a`, ["acme"]), { org: "acme", params: { repo: "a" } });
});
