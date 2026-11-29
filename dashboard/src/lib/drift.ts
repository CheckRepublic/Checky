import "server-only";

import { getManifest, getNoteIndex, getNotes, getRelations } from "./board";
import type { DiffEdge, DiffGraphModel, DiffItemInfo, DiffNode, DiffScope } from "./diffGraph";
import { formatInt, githubUrl } from "./format";
import { locations, num, rec, recList, str, strList, type CodeLocation, type Dict } from "./payload";
import type { Manifest, Note, Snapshot } from "./types";

// Drift between two snapshots: the pair, its drift items, the verdicts of the decision model,
// the changepoints and the model of the diff graph. Everything is computed on the server.

export type Direction = "worse" | "better" | "neutral";
export type VerdictValue = "intended" | "incidental" | "against_goal" | "goal_unknown";

export interface PairInfo {
  label: string;
  frame: string;
  fromCommit: string;
  toCommit: string;
  from: Snapshot | null;
  to: Snapshot | null;
  fromLabel: string;
  toLabel: string;
}

export interface DriftItem {
  note: Note;
  type: string;
  title: string;
  /** The summary of the note as one plain sentence, without the leading "Between a and b". */
  sentence: string;
  direction: Direction;
  magnitude: number;
  measures: Dict;
  modules: string[];
  selectors: string[];
  locations: CodeLocation[];
  /** Change ids such as "pr:412". */
  changes: string[];
}

export interface Verdict {
  note: Note;
  itemId: string;
  verdict: VerdictValue | string;
  confidence: number | null;
  basis: string[];
  againstDerivedAdr: boolean;
  model: string;
}

export interface Changepoint {
  note: Note;
  /** Labels of the two snapshots the step lies between. */
  labelFrom: string;
  labelTo: string;
  windowFrom: string;
  windowTo: string;
  /** Sum of the magnitudes of the graph differences of the step, per quarter. */
  score: number;
  /** Median score of all steps, or null when there were too few steps to compare. */
  median: number | null;
  steps: number | null;
  /** Differences in the module graph in the step. items holds the ids of the largest ones. */
  itemCount: number;
  modules: string[];
  items: string[];
}

export const VERDICT_LABEL: Record<string, string> = {
  intended: "intended",
  incidental: "incidental",
  against_goal: "against the goal",
  goal_unknown: "goal unknown",
};

/** Drift item types in the order of the page, with the heading of their table. */
export const DRIFT_GROUPS: readonly { id: string; title: string; types: readonly string[] }[] = [
  { id: "usages", title: "New usages", types: ["new_usage"] },
  { id: "removed", title: "Removed edges", types: ["edge_removed"] },
  { id: "weights", title: "Edge weights", types: ["edge_weight"] },
  { id: "targets", title: "Changed imports behind an edge", types: ["edge_targets"] },
  { id: "cycles", title: "Cycles", types: ["cycle_added", "cycle_removed", "cycle_merged", "cycle_split"] },
  { id: "metrics", title: "Metrics", types: ["metric_delta"] },
  { id: "hotspots", title: "Emerging hotspots", types: ["hotspot_emerging"] },
];

export const API_TYPES: readonly string[] = ["api_added", "api_removed", "api_path_changed", "api_changed"];

/**
 * `light` also resolves endpoints among the light snapshots. listPairs keeps it off: its callers have
 * always seen null for a light endpoint and handle that.
 */
function pairInfo(manifest: Manifest, raw: Manifest["pairs"][number], light = false): PairInfo {
  const extra = raw as unknown as Dict;
  const find = (commit: string) =>
    manifest.snapshots.find((snapshot) => snapshot.commit === commit) ?? (light ? manifest.all_snapshots.find((snapshot) => snapshot.commit === commit) : undefined) ?? null;
  const from = find(raw.from);
  const to = find(raw.to);
  return {
    label: str(raw.label),
    frame: str(raw.frame),
    fromCommit: str(raw.from),
    toCommit: str(raw.to),
    from,
    to,
    fromLabel: str(extra.from_label, from?.label ?? "before"),
    toLabel: str(extra.to_label, to?.label ?? "after"),
  };
}

/** The pairs of the export, in the order of the manifest. */
export async function listPairs(repo: string): Promise<PairInfo[]> {
  const manifest = await getManifest(repo);
  if (!manifest) return [];
  return manifest.pairs.map((pair) => pairInfo(manifest, pair)).filter((pair) => pair.label.length > 0);
}

/** Every pair of the export, light steps between neighbouring snapshots included, in the order of the manifest. */
export async function listAllPairs(repo: string): Promise<PairInfo[]> {
  const manifest = await getManifest(repo);
  if (!manifest) return [];
  // A step between quarter snapshots points at light snapshots, which only all_snapshots lists.
  return manifest.all_pairs.map((pair) => pairInfo(manifest, pair, true)).filter((pair) => pair.label.length > 0);
}

/** The pair with the given label, or the last one: the comparison that ends at the newest snapshot. */
export function pickPair(pairs: readonly PairInfo[], label?: string | null): PairInfo | null {
  if (pairs.length === 0) return null;
  return pairs.find((pair) => pair.label === label) ?? pairs.find((pair) => pair.toLabel === "head") ?? pairs.at(-1) ?? null;
}

function direction(value: unknown): Direction {
  return value === "worse" || value === "better" ? value : "neutral";
}

/**
 * The summary of a drift item without "Between a and b": the page names the pair once.
 * The first letter is raised, unless the sentence starts with a module name or a path.
 */
function sentenceOf(note: Note, modules: readonly string[]): string {
  const text = note.summary.replace(/^Between \S+ and \S+ /, "");
  const first = text.split(" ", 1)[0] ?? "";
  if (text === note.summary || modules.includes(first) || /[/.]/.test(first)) return text;
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function toItem(note: Note): DriftItem {
  const payload = note.payload;
  const title = str(payload.title) || note.summary || `Drift item ${note.id}`;
  return {
    note,
    type: str(payload.type, "unknown"),
    title,
    sentence: note.summary ? sentenceOf(note, strList(payload.modules)) : title,
    direction: direction(payload.direction),
    magnitude: num(payload.magnitude) ?? 0,
    measures: rec(payload.measures),
    modules: strList(payload.modules),
    selectors: strList(payload.graph_selectors),
    locations: locations(payload.locations),
    changes: strList(payload.changes),
  };
}

function inPair(note: Note, pair: PairInfo): boolean {
  if (note.frame === pair.frame) return true;
  return str(note.payload.from_commit) === pair.fromCommit && str(note.payload.to_commit) === pair.toCommit && pair.fromCommit !== "";
}

/** Drift items of one pair, largest first. Equal magnitudes are ordered by id. */
export async function driftItems(repo: string, pair: PairInfo): Promise<DriftItem[]> {
  const notes = await getNotes(repo, "drift.item");
  return notes
    .filter((note) => inPair(note, pair))
    .map(toItem)
    .sort((a, b) => b.magnitude - a.magnitude || a.note.id.localeCompare(b.note.id));
}

/** Counts before export limits. Older manifests can only describe the exported rows. */
export function driftCounts(manifest: Manifest | null, pair: PairInfo | null, items: readonly DriftItem[]) {
  const types = pair ? manifest?.drift_totals?.[pair.frame] : undefined;
  const directions = pair ? manifest?.drift_directions?.[pair.frame] : undefined;
  const measured = items.filter((item) => item.type !== "api_path_unresolved");
  return {
    exact: types !== undefined,
    exactDirections: directions !== undefined,
    total: types ? Object.values(types).reduce((sum, n) => sum + n, 0) - (types.api_path_unresolved ?? 0) : measured.length,
    count: (...wanted: string[]) => types
      ? wanted.reduce((sum, type) => sum + (type === "api_path_unresolved" ? 0 : types[type] ?? 0), 0)
      : measured.filter((item) => wanted.includes(item.type)).length,
    direction: (wanted: Direction) => directions
      ? (directions[wanted] ?? 0) - (wanted === "neutral" ? types?.api_path_unresolved ?? 0 : 0)
      : measured.filter((item) => item.direction === wanted).length,
  };
}

export function shownCount(shown: number, total: number): string {
  return shown < total ? `${formatInt(shown)} of ${formatInt(total)} shown` : "";
}

/** The verdict of the decision model per drift item id. With several verdicts the newest one counts. */
export async function driftVerdicts(repo: string): Promise<Map<string, Verdict>> {
  const notes = await getNotes(repo, "drift.verdict");
  const result = new Map<string, Verdict>();
  const sorted = [...notes].sort((a, b) => a.valid_from.localeCompare(b.valid_from) || a.id.localeCompare(b.id));
  for (const note of sorted) {
    const itemId = str(note.payload.drift_item);
    if (!itemId) continue;
    result.set(itemId, {
      note,
      itemId,
      verdict: str(note.payload.verdict, "goal_unknown"),
      confidence: num(note.payload.confidence) ?? note.confidence,
      basis: strList(note.payload.basis),
      againstDerivedAdr: note.payload.against_derived_adr === true,
      model: str(note.payload.model),
    });
  }
  return result;
}

/**
 * The changepoints of the repository, oldest first. A changepoint is a step between two neighbouring
 * snapshots, light ones included, so it belongs to the history and not to one key pair.
 */
export async function changepoints(repo: string): Promise<Changepoint[]> {
  const notes = await getNotes(repo, "drift.changepoint");
  return notes
    .map((note) => {
      const items = strList(note.payload.items);
      return {
        note,
        labelFrom: str(note.payload.label_from),
        labelTo: str(note.payload.label_to),
        windowFrom: str(note.payload.window_from),
        windowTo: str(note.payload.window_to),
        score: num(note.payload.score) ?? 0,
        median: num(note.payload.median_score),
        steps: num(note.payload.steps),
        itemCount: num(note.payload.item_count) ?? items.length,
        modules: strList(note.payload.modules),
        items,
      };
    })
    .sort((a, b) => a.windowFrom.localeCompare(b.windowFrom) || a.note.id.localeCompare(b.note.id));
}

// ---------------------------------------------------------------------------
// Repo metrics over all snapshots
// ---------------------------------------------------------------------------

export interface TrendPoint {
  /** Label of the snapshot, for example "t0" or "2025-04". */
  label: string;
  date: string;
  /** False for a light snapshot (a quarter start). */
  key: boolean;
  value: number;
  noteId: string;
}

export interface TrendSeries {
  metric: string;
  title: string;
  points: TrendPoint[];
}

/** The repo metrics of the charts over time, in the order of the page. */
export const TREND_METRICS: readonly { metric: string; title: string }[] = [
  { metric: "repo.modules", title: "Modules" },
  { metric: "repo.module_edges", title: "Module edges" },
  { metric: "repo.cross_module_refs", title: "References between modules" },
  { metric: "repo.cycle_count", title: "Module cycles" },
  { metric: "repo.loc", title: "Lines of code" },
];

/**
 * One series per repo metric with one point per snapshot, light snapshots included, in the order of
 * `metrics`. The date of a point is the date of its snapshot in the manifest. A metric with no value
 * at any snapshot is left out.
 */
export async function repoTrend(repo: string, metrics: readonly { metric: string; title: string }[] = TREND_METRICS): Promise<TrendSeries[]> {
  const [manifest, notes] = await Promise.all([getManifest(repo), getNotes(repo, "metric.value")]);
  if (!manifest) return [];
  const snapshots = new Map(manifest.all_snapshots.map((snapshot) => [snapshot.frame, snapshot]));
  const wanted = new Map(metrics.map((entry) => [entry.metric, [] as TrendPoint[]]));
  for (const note of notes) {
    if (note.payload.scope !== "repo") continue;
    const points = wanted.get(str(note.payload.metric));
    const snapshot = snapshots.get(note.frame);
    const value = num(note.payload.value);
    if (!points || !snapshot || value === null) continue;
    points.push({ label: snapshot.label, date: snapshot.date, key: snapshot.key !== false, value, noteId: note.id });
  }
  return metrics.map((entry) => ({
    ...entry,
    points: (wanted.get(entry.metric) ?? []).sort((a, b) => a.date.localeCompare(b.date) || a.label.localeCompare(b.label)),
  })).filter((series) => series.points.length > 0);
}

// ---------------------------------------------------------------------------
// The code and the changes behind a drift item
// ---------------------------------------------------------------------------

export interface CodeLine {
  /** The code.span note. */
  id: string;
  path: string;
  start: number | null;
  end: number | null;
  text: string;
  role: string;
  url: string;
}

/** The lines of code that evidence.spans attached to a drift item, in the order of the relations. */
export async function codeLines(repo: string, itemId: string): Promise<CodeLine[]> {
  const [relations, index] = await Promise.all([getRelations(repo), getNoteIndex(repo)]);
  const lines: CodeLine[] = [];
  for (const relation of relations.outgoing(itemId)) {
    if (relation.type !== "evidence") continue;
    const span = index.get(relation.to);
    if (!span || span.kind !== "code.span" || typeof span.payload.text !== "string") continue;
    lines.push({
      id: span.id,
      path: str(span.payload.path, span.locator?.path ?? ""),
      start: num(span.payload.start) ?? span.locator?.start ?? null,
      end: num(span.payload.end) ?? span.locator?.end ?? null,
      text: span.payload.text,
      role: str(span.payload.role),
      url: str(span.payload.url) || (span.locator?.url ?? ""),
    });
  }
  return lines.sort((a, b) => a.path.localeCompare(b.path) || (a.start ?? 0) - (b.start ?? 0) || a.id.localeCompare(b.id));
}

/**
 * The change notes a verdict rests on. classify.drift collects the changes that were merged between the
 * two snapshots in the modules of the item, so these are the changes linked to the item, not a proven cause.
 */
export function linkedChanges(verdict: Verdict | undefined, notes: ReadonlyMap<string, Note>): Note[] {
  if (!verdict) return [];
  return verdict.basis.map((id) => notes.get(id)).filter((note): note is Note => note !== undefined && note.kind === "change");
}

/** Link to the pull request of a change note on GitHub, or null for a lone commit. */
export function pullRequestUrl(github: string | undefined, change: Note): string | null {
  const number = num(change.payload.pr_number);
  return github && number !== null ? `https://github.com/${github}/pull/${number}` : null;
}

/** Short name of a note that a verdict or a decision cites: "PR #412", "ADR-0002", or the summary. */
export function sourceLabel(note: Note): string {
  if (note.kind === "change") {
    const pr = num(note.payload.pr_number);
    return pr !== null ? `PR #${pr}` : str(note.payload.change_id, note.summary);
  }
  if (note.kind === "github.pull_request" || note.kind === "github.issue") {
    const number = num(note.payload.number);
    return number !== null ? `${note.kind === "github.issue" ? "Issue" : "PR"} #${number}` : note.summary;
  }
  if (note.kind === "adr") return str(note.payload.adr_id, note.summary);
  if (note.kind === "rule") return str(note.payload.rule_id, note.summary);
  if (note.kind === "drift.changepoint") {
    const from = str(note.payload.label_from) || str(note.payload.window_from).slice(0, 10);
    const to = str(note.payload.label_to) || str(note.payload.window_to).slice(0, 10);
    return from && to ? `Changepoint ${from} to ${to}` : "Changepoint";
  }
  return note.summary || note.id;
}

/** What a cited note says, for the title of a link. */
export function sourceTitle(note: Note): string {
  return str(note.payload.title, note.summary);
}

// ---------------------------------------------------------------------------
// Diff graph
// ---------------------------------------------------------------------------

interface ModuleEdge {
  src: string;
  dst: string;
  weight: number;
}

interface ModuleGraph {
  note: Note;
  modules: Map<string, { group: string; files: number | null }>;
  edges: Map<string, ModuleEdge>;
}

/** Above this number of modules the graph shows the changed part only, unless the reader asks for all. */
export const FOCUS_ABOVE_MODULES = 30;
const MAX_NODES = 260;
const MAX_EDGES = 1600;
/** Changed edges in the focused graph. More cannot be read, so the largest changes are drawn and the rest stays in the tables. */
const MAX_CHANGED_EDGES = 28;
/** With this few changed edges the unchanged edges between the same modules are drawn too, as context. */
const CONTEXT_BELOW = 12;

const edgeKey = (src: string, dst: string) => `${src}->${dst}`;
/** Drift item types that are about one module edge. */
const EDGE_TYPES: readonly string[] = ["new_usage", "edge_removed", "edge_weight", "edge_targets"];

function readGraph(note: Note): ModuleGraph {
  const modules = new Map<string, { group: string; files: number | null }>();
  for (const entry of recList(note.payload.modules)) {
    const name = str(entry.name);
    if (name) modules.set(name, { group: str(entry.group), files: num(entry.files) });
  }
  const edges = new Map<string, ModuleEdge>();
  for (const edge of recList(note.payload.module_edges)) {
    const src = str(edge.src);
    const dst = str(edge.dst);
    if (!src || !dst || src === dst) continue;
    edges.set(edgeKey(src, dst), { src, dst, weight: num(edge.weight) ?? 1 });
    for (const name of [src, dst]) if (!modules.has(name)) modules.set(name, { group: "", files: null });
  }
  return { note, modules, edges };
}

async function graphAt(repo: string, snapshot: Snapshot | null, commit: string): Promise<ModuleGraph | null> {
  const notes = await getNotes(repo, "code.dependency_graph");
  const note =
    notes.find((entry) => snapshot !== null && entry.frame === snapshot.frame) ??
    notes.find((entry) => commit !== "" && str(entry.payload.commit) === commit);
  return note ? readGraph(note) : null;
}

/**
 * The module graph of the later snapshot with what changed since the earlier one.
 * Only modules and module edges are used: the file-level attachment is never read.
 * Returns null when the export holds neither a graph nor a drift item for the pair.
 */
export async function buildDiffGraph(repo: string, pair: PairInfo, wanted?: DiffScope): Promise<DiffGraphModel | null> {
  const [before, after, items, verdicts, index, manifest] = await Promise.all([
    graphAt(repo, pair.from, pair.fromCommit),
    graphAt(repo, pair.to, pair.toCommit),
    driftItems(repo, pair),
    driftVerdicts(repo),
    getNoteIndex(repo),
    getManifest(repo),
  ]);
  if (!after && !before && items.length === 0) return null;

  const nodes = new Map<string, DiffNode>();
  const edges = new Map<string, DiffEdge>();
  const node = (name: string): DiffNode => {
    let entry = nodes.get(name);
    if (!entry) {
      const info = after?.modules.get(name) ?? before?.modules.get(name);
      const status = after && before ? (after.modules.has(name) ? (before.modules.has(name) ? "same" : "added") : "removed") : "same";
      entry = { id: name, group: info?.group ?? "", files: info?.files ?? null, status, cycle: null, items: [] };
      nodes.set(name, entry);
    }
    return entry;
  };
  const edge = (src: string, dst: string): DiffEdge => {
    const key = edgeKey(src, dst);
    let entry = edges.get(key);
    if (!entry) {
      node(src);
      node(dst);
      entry = { id: key, source: src, target: dst, status: "same", before: null, after: null, inNewCycle: false, size: 0, imports: null, items: [] };
      edges.set(key, entry);
    }
    return entry;
  };

  for (const name of after?.modules.keys() ?? []) node(name);
  for (const name of before?.modules.keys() ?? []) node(name);
  for (const entry of after?.edges.values() ?? []) {
    const target = edge(entry.src, entry.dst);
    target.after = entry.weight;
    const old = before?.edges.get(target.id);
    if (old) target.before = old.weight;
    else if (before) target.status = "added";
  }
  for (const entry of before?.edges.values() ?? []) {
    if (after?.edges.has(edgeKey(entry.src, entry.dst))) continue;
    const target = edge(entry.src, entry.dst);
    target.before = entry.weight;
    target.status = after ? "removed" : "same";
  }

  // The drift items are the notes behind the picture. They also fill in what a missing graph cannot say.
  const itemInfo: Record<string, DiffItemInfo> = {};
  const cyclesAdded: string[][] = [];
  for (const item of items) {
    const src = str(item.measures.src);
    const dst = str(item.measures.dst);
    let used = false;
    if (EDGE_TYPES.includes(item.type) && src && dst && src !== dst) {
      const target = edge(src, dst);
      target.items.push(item.note.id);
      if (item.type === "new_usage") {
        target.status = "added";
        target.after ??= num(item.measures.weight_after);
      } else if (item.type === "edge_removed") {
        target.status = "removed";
        target.before ??= num(item.measures.weight_before);
      } else {
        if (target.status === "same") target.status = item.type === "edge_targets" ? "retargeted" : "changed";
        target.before ??= num(item.measures.weight_before);
        target.after ??= num(item.measures.weight_after);
        if (item.type === "edge_targets") target.imports = { added: num(item.measures.added_count) ?? 0, removed: num(item.measures.removed_count) ?? 0 };
      }
      used = true;
    } else if (item.type === "cycle_added" || item.type === "cycle_removed" || item.type === "cycle_merged" || item.type === "cycle_split") {
      // a merged cycle is a new cycle of its modules. A split leaves cycles behind: only the modules
      // that left every cycle count as out of one.
      const grows = item.type === "cycle_added" || item.type === "cycle_merged";
      const members = strList(item.measures.modules);
      const left = item.measures.left;
      const out = item.type === "cycle_split" || Array.isArray(left) ? new Set(strList(left)) : null;
      for (const name of members) {
        const target = node(name);
        target.items.push(item.note.id);
        if (grows) target.cycle = "added";
        else if (target.cycle === null && (out === null || out.has(name))) target.cycle = "removed";
      }
      if (grows) cyclesAdded.push(members);
      used = members.length > 0;
    }
    if (!used) continue;
    const verdict = verdicts.get(item.note.id);
    itemInfo[item.note.id] = {
      id: item.note.id,
      type: item.type,
      title: item.title,
      direction: item.direction,
      magnitude: item.magnitude,
      verdict: verdict
        ? { id: verdict.note.id, value: verdict.verdict, label: VERDICT_LABEL[verdict.verdict] ?? verdict.verdict, againstDerivedAdr: verdict.againstDerivedAdr }
        : null,
      changes: linkedChanges(verdict, index)
        .slice(0, 4)
        .map((change) => ({ id: change.id, label: sourceLabel(change), title: sourceTitle(change) })),
      code: item.locations.slice(0, 2).map((location) => ({
        label: `${location.path.split("/").at(-1) ?? location.path}${location.start !== null ? ` L${location.start}` : ""}`,
        url: githubUrl(manifest?.github, { commit: item.type === "edge_removed" ? pair.fromCommit : pair.toCommit, path: location.path, start: location.start, end: location.end }),
      })),
    };
  }
  for (const members of cyclesAdded) {
    const set = new Set(members);
    for (const entry of edges.values()) {
      if (entry.status !== "removed" && set.has(entry.source) && set.has(entry.target)) {
        entry.inNewCycle = true;
        for (const item of items) {
          if ((item.type === "cycle_added" || item.type === "cycle_merged") && strList(item.measures.modules).join("|") === members.join("|") && !entry.items.includes(item.note.id)) {
            entry.items.push(item.note.id);
          }
        }
      }
    }
  }

  for (const entry of edges.values()) {
    if (entry.status === "added") entry.size = entry.after ?? 0;
    else if (entry.status === "removed") entry.size = entry.before ?? 0;
    else if (entry.status === "changed") entry.size = Math.abs((entry.after ?? 0) - (entry.before ?? 0));
    else if (entry.imports) entry.size = entry.imports.added + entry.imports.removed;
  }

  const allNodes = [...nodes.values()].sort((a, b) => a.id.localeCompare(b.id));
  const allEdges = [...edges.values()].sort((a, b) => a.id.localeCompare(b.id));
  const count = (status: DiffEdge["status"]) => allEdges.filter((entry) => entry.status === status).length;
  const totals = {
    added: count("added"),
    removed: count("removed"),
    changed: count("changed"),
    retargeted: count("retargeted"),
    same: count("same"),
    modules: allNodes.length,
  };
  const changedEdges = allEdges.filter((entry) => entry.status !== "same").sort((a, b) => b.size - a.size || a.id.localeCompare(b.id));

  let scope: DiffScope = wanted ?? (allNodes.length > FOCUS_ABOVE_MODULES ? "changes" : "all");
  let truncated = false;
  if (scope === "all" && (allNodes.length > MAX_NODES || allEdges.length > MAX_EDGES)) {
    scope = "changes";
    truncated = true;
  }

  let shownNodes = allNodes;
  let shownEdges = allEdges;
  if (scope === "changes") {
    // The largest changes first. With many changes only these are drawn, and every change stays in the tables.
    const drawn = new Set(changedEdges.slice(0, MAX_CHANGED_EDGES).map((entry) => entry.id));
    const cut = changedEdges.length > drawn.size;
    const keep = new Set<string>();
    for (const entry of allEdges) {
      if (drawn.has(entry.id)) {
        keep.add(entry.source);
        keep.add(entry.target);
      }
    }
    if (!cut) for (const entry of allNodes) if (entry.status !== "same" || entry.cycle !== null) keep.add(entry.id);
    const context = drawn.size <= CONTEXT_BELOW;
    shownNodes = allNodes.filter((entry) => keep.has(entry.id));
    shownEdges = allEdges.filter((entry) => drawn.has(entry.id) || (context && entry.status === "same" && keep.has(entry.source) && keep.has(entry.target)));
  }
  if (shownEdges.length > MAX_EDGES) {
    // Too many edges to draw: the unchanged ones with the fewest references go first.
    const changed = shownEdges.filter((entry) => entry.status !== "same");
    const same = shownEdges
      .filter((entry) => entry.status === "same")
      .sort((a, b) => (b.after ?? 0) - (a.after ?? 0) || a.id.localeCompare(b.id))
      .slice(0, Math.max(0, MAX_EDGES - changed.length));
    shownEdges = [...changed, ...same].sort((a, b) => a.id.localeCompare(b.id));
    truncated = true;
  }

  return {
    pair: { label: pair.label, fromLabel: pair.fromLabel, toLabel: pair.toLabel },
    nodes: shownNodes,
    edges: shownEdges,
    items: itemInfo,
    totals,
    hidden: { modules: allNodes.length - shownNodes.length, edges: allEdges.length - shownEdges.length },
    drawn: { changed: shownEdges.filter((entry) => entry.status !== "same").length, changedTotal: changedEdges.length },
    scope,
    canShowAll: allNodes.length <= MAX_NODES && allEdges.length <= MAX_EDGES,
    truncated,
    basis: after && before ? "graphs" : after ? "later_graph" : "items",
    graphNotes: { before: before?.note.id ?? null, after: after?.note.id ?? null },
  };
}

/** Looks notes up by id and keeps the ones the export holds. */
export async function notesByIds(repo: string, ids: readonly string[]): Promise<Note[]> {
  const index = await getNoteIndex(repo);
  return ids.map((id) => index.get(id)).filter((note): note is Note => note !== undefined);
}
