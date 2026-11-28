import "server-only";

import { getAttachment, getManifest, getNotes } from "./board";
import { pickSnapshot } from "./snapshots";
import type { Note, Snapshot } from "./types";

// The module graph of one snapshot, read from its code.dependency_graph note.
// Everything here runs on the server. A view gets only the part it draws.

export interface EdgeSample {
  src_file: string;
  dst_file: string;
  line: number | null;
  heuristic: boolean | null;
}

export interface GraphModule {
  name: string;
  group: string;
  files: number;
  loc: number;
  /** Modules that depend on this module. */
  fanIn: number;
  /** Modules this module depends on. */
  fanOut: number;
  /** File-level references into and out of the module. */
  weightIn: number;
  weightOut: number;
  /** Index into ModuleGraph.cycles, or -1. */
  cycle: number;
}

export interface GraphEdge {
  src: string;
  dst: string;
  /** Number of file-level references. */
  weight: number;
  /** Both ends are in the same cycle. */
  inCycle: boolean;
  samples: EdgeSample[];
}

export interface ModuleGraph {
  note: Note;
  snapshot: Snapshot | null;
  commit: string;
  /** Sorted by group, then by name. */
  modules: GraphModule[];
  /** Sorted by source, then by target. Self references are left out. */
  edges: GraphEdge[];
  /** Strongly connected components with more than one module, each sorted by name. */
  cycles: string[][];
  byName: Map<string, GraphModule>;
  edgeByKey: Map<string, GraphEdge>;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const text = (value: unknown): string => (typeof value === "string" ? value : "");
const number = (value: unknown): number => (typeof value === "number" && Number.isFinite(value) ? value : 0);

export const edgeKey = (src: string, dst: string): string => `${src}->${dst}`;

/** Splits a graph selector such as "exam->lecture". Returns null for any other text. */
export function parseSelector(selector: string): { src: string; dst: string } | null {
  const at = selector.indexOf("->");
  if (at <= 0 || at + 2 >= selector.length) return null;
  return { src: selector.slice(0, at).trim(), dst: selector.slice(at + 2).trim() };
}

/** Strongly connected components (Tarjan, without recursion). Input and output are indexes. */
function components(count: number, next: number[][]): number[][] {
  const index = new Array<number>(count).fill(-1);
  const low = new Array<number>(count).fill(0);
  const onStack = new Array<boolean>(count).fill(false);
  const stack: number[] = [];
  const result: number[][] = [];
  let counter = 0;

  for (let start = 0; start < count; start++) {
    if (index[start] !== -1) continue;
    const work: [number, number][] = [[start, 0]];
    while (work.length > 0) {
      const frame = work[work.length - 1]!;
      const [node, position] = frame;
      if (position === 0) {
        index[node] = counter;
        low[node] = counter;
        counter++;
        stack.push(node);
        onStack[node] = true;
      }
      const targets = next[node] ?? [];
      if (position < targets.length) {
        frame[1] = position + 1;
        const target = targets[position]!;
        if (index[target] === -1) work.push([target, 0]);
        else if (onStack[target]) low[node] = Math.min(low[node]!, index[target]!);
        continue;
      }
      if (low[node] === index[node]) {
        const component: number[] = [];
        for (;;) {
          const member = stack.pop()!;
          onStack[member] = false;
          component.push(member);
          if (member === node) break;
        }
        result.push(component);
      }
      work.pop();
      const parent = work[work.length - 1];
      if (parent) low[parent[0]] = Math.min(low[parent[0]]!, low[node]!);
    }
  }
  return result;
}

function build(note: Note, snapshot: Snapshot | null): ModuleGraph {
  const payload = note.payload;
  const byName = new Map<string, GraphModule>();
  const add = (name: string, group = "", files = 0, loc = 0) => {
    if (name.length === 0 || byName.has(name)) return;
    byName.set(name, { name, group, files, loc, fanIn: 0, fanOut: 0, weightIn: 0, weightOut: 0, cycle: -1 });
  };
  for (const raw of Array.isArray(payload.modules) ? payload.modules : []) {
    if (isRecord(raw)) add(text(raw.name), text(raw.group), number(raw.files), number(raw.loc));
  }

  const edgeByKey = new Map<string, GraphEdge>();
  for (const raw of Array.isArray(payload.module_edges) ? payload.module_edges : []) {
    if (!isRecord(raw)) continue;
    const src = text(raw.src);
    const dst = text(raw.dst);
    if (src.length === 0 || dst.length === 0 || src === dst) continue;
    // An edge may name a module that the module list lacks. It still gets a node.
    add(src);
    add(dst);
    const samples: EdgeSample[] = (Array.isArray(raw.samples) ? raw.samples : []).filter(isRecord).map((sample) => ({
      src_file: text(sample.src_file),
      dst_file: text(sample.dst_file),
      line: typeof sample.line === "number" ? sample.line : null,
      heuristic: typeof sample.heuristic === "boolean" ? sample.heuristic : null,
    }));
    const key = edgeKey(src, dst);
    const known = edgeByKey.get(key);
    if (known) {
      known.weight += number(raw.weight);
      known.samples.push(...samples);
    } else {
      edgeByKey.set(key, { src, dst, weight: number(raw.weight), inCycle: false, samples });
    }
  }

  const modules = [...byName.values()].sort((a, b) => a.group.localeCompare(b.group) || a.name.localeCompare(b.name));
  const edges = [...edgeByKey.values()].sort((a, b) => a.src.localeCompare(b.src) || a.dst.localeCompare(b.dst));

  const position = new Map(modules.map((module, index) => [module.name, index]));
  const next: number[][] = modules.map(() => []);
  for (const edge of edges) {
    const from = byName.get(edge.src)!;
    const to = byName.get(edge.dst)!;
    from.fanOut += 1;
    from.weightOut += edge.weight;
    to.fanIn += 1;
    to.weightIn += edge.weight;
    next[position.get(edge.src)!]!.push(position.get(edge.dst)!);
  }

  const cycles = components(modules.length, next)
    .filter((component) => component.length > 1)
    .map((component) => component.map((index) => modules[index]!.name).sort((a, b) => a.localeCompare(b)))
    .sort((a, b) => b.length - a.length || a[0]!.localeCompare(b[0]!));
  cycles.forEach((members, cycle) => {
    for (const name of members) byName.get(name)!.cycle = cycle;
  });
  for (const edge of edges) {
    const cycle = byName.get(edge.src)!.cycle;
    edge.inCycle = cycle !== -1 && cycle === byName.get(edge.dst)!.cycle;
  }

  return { note, snapshot, commit: text(payload.commit) || (snapshot?.commit ?? ""), modules, edges, cycles, byName, edgeByKey };
}

const graphCache = new WeakMap<Note, ModuleGraph>();

/** The dependency graph note of a snapshot: the note in its frame, or one for its commit. */
export async function getGraphNote(repo: string, snapshot: Snapshot | null): Promise<Note | null> {
  const notes = (await getNotes(repo, "code.dependency_graph")).filter((note) => note.status !== "rejected" && note.status !== "superseded");
  if (notes.length === 0) return null;
  if (!snapshot) return notes.at(-1) ?? null;
  return notes.find((note) => note.frame === snapshot.frame) ?? notes.find((note) => note.payload.commit === snapshot.commit) ?? null;
}

/** The module graph by frame key or label. A recorded frame must still be a key snapshot. */
export async function getModuleGraph(repo: string, snapshotLabel?: string | null, frame?: string): Promise<ModuleGraph | null> {
  const manifest = await getManifest(repo);
  const snapshot = frame ? manifest?.snapshots.find((snapshot) => snapshot.frame === frame) ?? null : pickSnapshot(manifest, snapshotLabel);
  if (frame && !snapshot) return null;
  const note = await getGraphNote(repo, snapshot);
  if (!note) return null;
  const hit = graphCache.get(note);
  if (hit && hit.snapshot === snapshot) return hit;
  const graph = build(note, snapshot);
  graphCache.set(note, graph);
  return graph;
}

// ---------------------------------------------------------------------------
// File-level edges from the attachment
// ---------------------------------------------------------------------------

export interface FileEdge {
  srcFile: string;
  dstFile: string;
  srcModule: string;
  dstModule: string;
  /** Line of the reference in the source file. */
  line: number;
  /** The resolver found the reference by a heuristic and not through an import. */
  heuristic: boolean;
}

export interface ModuleFileEdges {
  /** False when the export holds no attachment for the graph note. */
  available: boolean;
  /** References from other modules into the module, in path order. */
  incoming: FileEdge[];
  /** References from the module into other modules, in path order. */
  outgoing: FileEdge[];
  /** Number of file pairs before the cut. */
  incomingTotal: number;
  outgoingTotal: number;
  /** References between files inside the module. */
  internal: number;
}

/**
 * The file-level edges of one module, in path order. Reads the compact attachment
 * {"files", "file_module", "modules", "edges": [[src, dst, line, flag]]} in one pass.
 * The resolver writes one row per file pair, so a pair has no count. Its weight is always 1.
 */
export async function getModuleFileEdges(repo: string, graph: ModuleGraph, module: string, limit = 30): Promise<ModuleFileEdges> {
  const empty: ModuleFileEdges = { available: false, incoming: [], outgoing: [], incomingTotal: 0, outgoingTotal: 0, internal: 0 };
  const attachment = graph.note.has_attachment ? await getAttachment(repo, graph.note.id) : null;
  if (!isRecord(attachment)) return empty;
  const files = Array.isArray(attachment.files) ? (attachment.files as unknown[]) : [];
  const fileModule = Array.isArray(attachment.file_module) ? (attachment.file_module as unknown[]) : [];
  const names = Array.isArray(attachment.modules) ? (attachment.modules as unknown[]) : [];
  const edges = Array.isArray(attachment.edges) ? (attachment.edges as unknown[]) : [];
  const target = names.indexOf(module);
  if (target === -1) return { ...empty, available: true };

  const count = files.length;
  const into = new Map<number, FileEdge>();
  const out = new Map<number, FileEdge>();
  let internal = 0;
  const moduleOf = (file: number): number => (typeof fileModule[file] === "number" ? (fileModule[file] as number) : -1);
  const nameOf = (index: number): string => (index >= 0 && typeof names[index] === "string" ? (names[index] as string) : "");

  for (const raw of edges) {
    if (!Array.isArray(raw)) continue;
    const src = raw[0];
    const dst = raw[1];
    if (typeof src !== "number" || typeof dst !== "number") continue;
    const srcModule = moduleOf(src);
    const dstModule = moduleOf(dst);
    if (srcModule !== target && dstModule !== target) continue;
    if (srcModule === dstModule) {
      internal++;
      continue;
    }
    const bucket = srcModule === target ? out : into;
    const key = src * count + dst;
    const line = typeof raw[2] === "number" ? raw[2] : 0;
    const heuristic = raw[3] === 1;
    const known = bucket.get(key);
    if (known) {
      // No export of the resolver repeats a pair. A repeated one still gives one row.
      known.heuristic ||= heuristic;
      if (line > 0 && (known.line === 0 || line < known.line)) known.line = line;
    } else {
      bucket.set(key, {
        srcFile: text(files[src]),
        dstFile: text(files[dst]),
        srcModule: nameOf(srcModule),
        dstModule: nameOf(dstModule),
        line,
        heuristic,
      });
    }
  }

  const first = (bucket: Map<number, FileEdge>): FileEdge[] =>
    [...bucket.values()].sort((a, b) => a.srcFile.localeCompare(b.srcFile) || a.dstFile.localeCompare(b.dstFile)).slice(0, limit);

  return { available: true, incoming: first(into), outgoing: first(out), incomingTotal: into.size, outgoingTotal: out.size, internal };
}

/** Link to a line of a file at the commit of the graph. null without a GitHub repo or commit. */
export function fileUrl(github: string | undefined, commit: string, file: string, line?: number | null): string | null {
  if (!github || !commit || !file) return null;
  const encoded = file.split("/").map(encodeURIComponent).join("/");
  return `https://github.com/${github}/blob/${commit}/${encoded}${line && line > 0 ? `#L${line}` : ""}`;
}
