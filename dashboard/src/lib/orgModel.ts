// The org rollup as the views read it: normalising the two files of the export and the orderings,
// filters and sums the org pages share. No file access and no Next import, so the tests run it as is.

import type {
  OrgDrift,
  OrgEdge,
  OrgExport,
  OrgFinding,
  OrgFindingCounts,
  OrgNode,
  OrgRef,
  OrgRepo,
  OrgRepoSource,
  OrgRepoStatus,
  OrgTrendSeries,
  Snapshot,
} from "./types";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const asArray = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
const asNumber = (value: unknown): number => (typeof value === "number" && Number.isFinite(value) ? value : 0);
const asString = (value: unknown, fallback = ""): string => (typeof value === "string" ? value : fallback);
const asNullableString = (value: unknown): string | null => (typeof value === "string" && value.length > 0 ? value : null);
const strings = (value: unknown): string[] => asArray(value).filter((item): item is string => typeof item === "string");

function counts(value: unknown): Record<string, number> {
  const out: Record<string, number> = {};
  if (isRecord(value)) for (const [key, count] of Object.entries(value)) out[key] = asNumber(count);
  return out;
}

const SOURCES: ReadonlySet<string> = new Set(["file", "inline", "discovered"]);
const STATUSES: ReadonlySet<string> = new Set(["ok", "failed", "missing"]);

// ---------------------------------------------------------------------------
// index.json
// ---------------------------------------------------------------------------

/** The "orgs" list of index.json. An export from before orgs has no such key: no orgs. */
export function normaliseOrgRefs(index: unknown): OrgRef[] {
  if (!isRecord(index)) return [];
  return asArray(index.orgs)
    .filter(isRecord)
    .map((org) => ({
      name: asString(org.name),
      display_name: asString(org.display_name) || asString(org.name),
      github: asNullableString(org.github),
      repos: strings(org.repos),
    }))
    .filter((org) => org.name !== "");
}

// ---------------------------------------------------------------------------
// _orgs/<org>.json
// ---------------------------------------------------------------------------

function toSnapshot(value: unknown): Snapshot | null {
  if (!isRecord(value)) return null;
  return { label: asString(value.label), commit: asString(value.commit), date: asString(value.date), frame: asString(value.frame) };
}

function toFindingCounts(value: unknown): OrgFindingCounts {
  const raw = isRecord(value) ? value : {};
  return {
    ranked: asNumber(raw.ranked),
    not_analysed: asNumber(raw.not_analysed),
    by_detector: counts(raw.by_detector),
    by_category: counts(raw.by_category),
    at_cap: strings(raw.at_cap),
    ranking_overridden: raw.ranking_overridden === true,
  };
}

function toFinding(value: unknown): OrgFinding | null {
  if (!isRecord(value) || typeof value.id !== "string" || typeof value.rank !== "number") return null;
  return {
    id: value.id,
    key: asString(value.key),
    rank: value.rank,
    score: asNumber(value.score),
    title: asString(value.title),
    detector: asString(value.detector),
    category: asString(value.category),
    modules: strings(value.modules),
  };
}

function toTrend(value: unknown): OrgTrendSeries[] {
  return asArray(value)
    .filter(isRecord)
    .map((series) => ({
      metric: asString(series.metric),
      points: asArray(series.points)
        .filter(isRecord)
        .filter((point) => typeof point.value === "number" && Number.isFinite(point.value) && !Number.isNaN(Date.parse(asString(point.date))))
        .map((point) => ({ label: asString(point.label), date: asString(point.date), value: point.value as number, key: point.key !== false })),
    }))
    .filter((series) => series.metric !== "" && series.points.length > 0);
}

function toDrift(value: unknown): OrgDrift | null {
  if (!isRecord(value)) return null;
  return {
    pair: asString(value.pair),
    from_date: asString(value.from_date),
    to_date: asString(value.to_date),
    totals: counts(value.totals),
    directions: counts(value.directions),
  };
}

function toRepo(value: unknown): OrgRepo | null {
  if (!isRecord(value) || typeof value.name !== "string" || value.name === "") return null;
  const status = asString(value.status, "ok");
  const source = asString(value.source, "file");
  const usage = isRecord(value.usage) ? value.usage : {};
  const links = isRecord(value.links) ? value.links : {};
  const ok = STATUSES.has(status) ? (status as OrgRepoStatus) : "failed";
  return {
    name: value.name,
    display_name: asString(value.display_name) || value.name,
    github: asString(value.github),
    source: SOURCES.has(source) ? (source as OrgRepoSource) : "file",
    status: ok,
    error: asNullableString(value.error),
    source_generated_at: asNullableString(value.source_generated_at),
    head: ok === "ok" ? toSnapshot(value.head) : null,
    findings: toFindingCounts(value.findings),
    top_findings: asArray(value.top_findings)
      .map(toFinding)
      .filter((finding): finding is OrgFinding => finding !== null)
      .sort((a, b) => a.rank - b.rank),
    metrics: counts(value.metrics),
    trend: toTrend(value.trend),
    drift: toDrift(value.drift),
    usage: { input_tokens: asNumber(usage.input_tokens), output_tokens: asNumber(usage.output_tokens), cost_usd: asNumber(usage.cost_usd) },
    links: { depends_on: asNumber(links.depends_on), used_by: asNumber(links.used_by) },
  };
}

function toEdge(value: unknown): OrgEdge | null {
  if (!isRecord(value) || typeof value.src !== "string" || typeof value.dst !== "string") return null;
  return {
    src: value.src,
    dst: value.dst,
    kind: asString(value.kind),
    weight: asNumber(value.weight),
    files: asNumber(value.files),
    exact: asNumber(value.exact),
    package: asNumber(value.package),
    test_only: value.test_only === true,
    packages: strings(value.packages),
    consumer_note: asString(value.consumer_note),
    provider_note: asString(value.provider_note),
    consumer_commit: asString(value.consumer_commit),
    provider_commit: asString(value.provider_commit),
    samples: asArray(value.samples)
      .filter(isRecord)
      .map((sample) => ({ file: asString(sample.file), line: asNumber(sample.line), name: asString(sample.name) }))
      .filter((sample) => sample.file !== ""),
  };
}

function toNode(value: unknown): OrgNode | null {
  if (!isRecord(value) || typeof value.repo !== "string") return null;
  return { repo: value.repo, loc: asNumber(value.loc), findings: asNumber(value.findings) };
}

/** Lines of code of a repo at head, 0 when the export does not measure them. */
export function repoLines(repo: OrgRepo): number {
  return repo.metrics["repo.loc"] ?? 0;
}

/** Sums over the member repos, for a rollup that does not carry its totals. */
export function computeTotals(repos: readonly OrgRepo[], edges: readonly OrgEdge[]): OrgExport["totals"] {
  return {
    repos: repos.length,
    failed: repos.filter((repo) => repo.status !== "ok").length,
    ranked: repos.reduce((sum, repo) => sum + repo.findings.ranked, 0),
    loc: repos.reduce((sum, repo) => sum + repoLines(repo), 0),
    cost_usd: repos.reduce((sum, repo) => sum + repo.usage.cost_usd, 0),
    edges: edges.length,
  };
}

/**
 * The rollup of one org. null when the file is not an org file. `name` is the org of the address: a
 * file whose own name differs is still shown under the address it was found at.
 */
export function normaliseOrg(raw: unknown, name: string): OrgExport | null {
  if (!isRecord(raw)) return null;
  const repos = asArray(raw.repos)
    .map(toRepo)
    .filter((repo): repo is OrgRepo => repo !== null);
  const graph = isRecord(raw.graph) ? raw.graph : {};
  const edges = asArray(graph.edges)
    .map(toEdge)
    .filter((edge): edge is OrgEdge => edge !== null);
  const totals = isRecord(raw.totals) ? raw.totals : null;
  const computed = computeTotals(repos, edges);
  const nodes = asArray(graph.nodes)
    .map(toNode)
    .filter((node): node is OrgNode => node !== null);
  return {
    org: name,
    display_name: asString(raw.display_name) || name,
    github: asNullableString(raw.github),
    generated_at: asString(raw.generated_at),
    content_hash: asString(raw.content_hash),
    repos,
    totals: totals
      ? {
          repos: asNumber(totals.repos),
          failed: asNumber(totals.failed),
          ranked: asNumber(totals.ranked),
          loc: asNumber(totals.loc),
          cost_usd: asNumber(totals.cost_usd),
          edges: asNumber(totals.edges),
        }
      : computed,
    graph: {
      // A graph without nodes still has the repos: every member is a node, as on the map.
      nodes: nodes.length > 0 ? nodes : repos.map((repo) => ({ repo: repo.name, loc: repoLines(repo), findings: repo.findings.ranked })),
      edges,
      ambiguous: asNumber(graph.ambiguous),
      unmatched_declared: asNumber(graph.unmatched_declared),
    },
  };
}

// ---------------------------------------------------------------------------
// Findings across repos
// ---------------------------------------------------------------------------

export interface OrgFindingRow {
  repo: string;
  repoName: string;
  finding: OrgFinding;
}

const byName = (a: string, b: string): number => (a < b ? -1 : a > b ? 1 : 0);

/**
 * The top findings of every repo, merged without comparing scores across repos: every repo's #1, then
 * every #2, then every #3. Inside one rank the repo name decides, not the score: putting the higher score
 * first would itself be a comparison across repos. The position of a row in this list is not a rank of
 * the org and must not be shown as one.
 */
export function interleaveFindings(repos: readonly OrgRepo[]): OrgFindingRow[] {
  const rows = repos.flatMap((repo) => repo.top_findings.map((finding) => ({ repo: repo.name, repoName: repo.display_name, finding })));
  return rows.sort((a, b) => a.finding.rank - b.finding.rank || byName(a.repo, b.repo) || byName(a.finding.id, b.finding.id));
}

/**
 * The repos in the order of the "By repository" view: the ones most others use first, then the ones with
 * more ranked findings, then by name; repos without data last. It is a place to start
 * reading and says nothing about whose findings matter more.
 */
export function orderRepoBlocks(repos: readonly OrgRepo[]): OrgRepo[] {
  return [...repos].sort(
    (a, b) =>
      Number(a.status !== "ok") - Number(b.status !== "ok") ||
      b.links.used_by - a.links.used_by ||
      b.findings.ranked - a.findings.ranked ||
      byName(a.name, b.name),
  );
}

export type OrgRepoSort = "used" | "findings" | "lines" | "name";

export const ORG_REPO_SORTS: readonly OrgRepoSort[] = ["used", "findings", "lines", "name"];

/** The sort of the overview table from its search param; anything else is the default. */
export function parseRepoSort(value: string | null | undefined): OrgRepoSort {
  return ORG_REPO_SORTS.find((sort) => sort === value) ?? "used";
}

/**
 * The rows of the overview table. Numbers sort from the largest, names from A. Every sort falls back to
 * the default order for ties. Repos without data stay at the end whatever the sort, so a missing number
 * never reads as a zero at the bottom of a ranking.
 */
export function sortOrgRepos<R extends OrgRepo>(repos: readonly R[], sort: OrgRepoSort): R[] {
  const key: Record<OrgRepoSort, (a: R, b: R) => number> = {
    used: (a, b) => b.links.used_by - a.links.used_by,
    findings: (a, b) => b.findings.ranked - a.findings.ranked,
    lines: (a, b) => repoLines(b) - repoLines(a),
    name: (a, b) => byName(a.display_name.toLowerCase(), b.display_name.toLowerCase()),
  };
  return [...repos].sort(
    (a, b) =>
      Number(a.status !== "ok") - Number(b.status !== "ok") ||
      key[sort](a, b) ||
      b.links.used_by - a.links.used_by ||
      b.findings.ranked - a.findings.ranked ||
      byName(a.name, b.name),
  );
}

export type OrgFindingFilter = "repo" | "detector" | "category";

export const ORG_FINDING_FILTERS: readonly OrgFindingFilter[] = ["repo", "detector", "category"];

const FILTER_VALUE: Record<OrgFindingFilter, (row: OrgFindingRow) => string> = {
  repo: (row) => row.repo,
  detector: (row) => row.finding.detector,
  category: (row) => row.finding.category,
};

export function filterValue(row: OrgFindingRow, filter: OrgFindingFilter): string {
  return FILTER_VALUE[filter](row);
}

/** Rows that match every chosen filter, in their order. An empty value or a skipped filter lets everything through. */
export function filterFindings(rows: readonly OrgFindingRow[], chosen: Partial<Record<OrgFindingFilter, string>>, skip?: OrgFindingFilter): OrgFindingRow[] {
  return rows.filter((row) => ORG_FINDING_FILTERS.every((filter) => filter === skip || !chosen[filter] || FILTER_VALUE[filter](row) === chosen[filter]));
}

/** How many rows have each value of a filter, most first, then by value. */
export function countValues(rows: readonly OrgFindingRow[], filter: OrgFindingFilter): [string, number][] {
  const found = new Map<string, number>();
  for (const row of rows) {
    const value = FILTER_VALUE[filter](row);
    if (value) found.set(value, (found.get(value) ?? 0) + 1);
  }
  return [...found.entries()].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
}

/** Detectors at their cap in any repo: a count of theirs is a lower bound (docs/adr/0147). */
export function detectorsAtCap(repos: readonly OrgRepo[]): Map<string, Set<string>> {
  const out = new Map<string, Set<string>>();
  for (const repo of repos) {
    for (const detector of repo.findings.at_cap) {
      const set = out.get(detector) ?? new Set<string>();
      set.add(repo.name);
      out.set(detector, set);
    }
  }
  return out;
}

// ---------------------------------------------------------------------------
// Trend and freshness
// ---------------------------------------------------------------------------

/** Metrics with a series in at least one repo, in the order of `preferred` and then by id. */
export function trendMetrics(repos: readonly OrgRepo[], preferred: readonly string[] = []): string[] {
  const found = new Set(repos.flatMap((repo) => repo.trend.map((series) => series.metric)));
  const first = preferred.filter((metric) => found.has(metric));
  const rest = [...found].filter((metric) => !preferred.includes(metric)).sort();
  return [...first, ...rest];
}

/** True when a repo's export was written after the one the rollup read, so its numbers here may be old. */
export function newerThanRollup(repo: OrgRepo, currentGeneratedAt: string | null | undefined): boolean {
  if (!currentGeneratedAt || !repo.source_generated_at) return false;
  const now = Date.parse(currentGeneratedAt);
  const then = Date.parse(repo.source_generated_at);
  return Number.isFinite(now) && Number.isFinite(then) && now > then;
}

const DAY = 24 * 60 * 60 * 1000;
/** A latest snapshot this much older than the newest one of the org gets a note. */
export const STALE_DAYS = 90;

/**
 * How many months the latest snapshot of a repo lies behind the newest latest snapshot of the org, or
 * null when it is within STALE_DAYS or a date is missing. Side by side, a snapshot from last year and one
 * from last week look like the same moment unless the table says so.
 */
export function monthsBehind(date: string | null | undefined, newest: string | null | undefined): number | null {
  const then = Date.parse(date ?? "");
  const now = Date.parse(newest ?? "");
  if (!Number.isFinite(then) || !Number.isFinite(now) || now - then <= STALE_DAYS * DAY) return null;
  return Math.max(3, Math.round((now - then) / (30.44 * DAY)));
}

/** The newest date of the latest snapshots of the repos, or null when none has one. */
export function newestHead(repos: readonly OrgRepo[]): string | null {
  let best: string | null = null;
  for (const repo of repos) {
    const date = repo.head?.date;
    if (date && Number.isFinite(Date.parse(date)) && (best === null || Date.parse(date) > Date.parse(best))) best = date;
  }
  return best;
}

/** The repos one repo uses and the repos that use it, each once whatever the kinds of link, by name. */
export function neighbours(edges: readonly OrgEdge[], repo: string): { uses: string[]; usedBy: string[] } {
  const uses = new Set<string>();
  const usedBy = new Set<string>();
  for (const edge of edges) {
    if (edge.src === repo && edge.dst !== repo) uses.add(edge.dst);
    if (edge.dst === repo && edge.src !== repo) usedBy.add(edge.src);
  }
  return { uses: [...uses].sort(byName), usedBy: [...usedBy].sort(byName) };
}

/** The orgs a repo belongs to, in the order of the list. */
export function orgsContaining(orgs: readonly OrgRef[], repo: string): OrgRef[] {
  return orgs.filter((org) => org.repos.includes(repo));
}
