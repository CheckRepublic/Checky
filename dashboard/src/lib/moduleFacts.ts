// The measures the module map can colour its modules by, and the pairs of modules that change together,
// read from the payload of a module.facts note (one per key snapshot, deterministic, no model).
// Pure: the map reads the note on the server and hands the canvas only what it draws.
// Only relative imports, so the tests run the helpers in Node (scripts/moduleFacts.test.mjs).

import { joinClauses, topList } from "./chartSummary";

export type MeasureId = "untested" | "one_author" | "bugs" | "thin";
export type ColourBy = "structure" | MeasureId;
export type ChordsBy = "uses" | "cochange";

export const COLOUR_PARAM = "colour";
export const CHORDS_PARAM = "chords";

export interface FactsModule {
  module: string;
  files: number;
  loc: number | null;
  tested_files: number | null;
  tested_share: number | null;
  one_author_files: number | null;
  one_author_share: number | null;
  changes: number;
  bug_fixes: number | null;
  bug_fixes_per_kloc: number | null;
  review_prs: number;
  thin_prs: number;
  thin_share: number | null;
}

export interface FactsPair {
  a: string;
  b: string;
  shared: number;
  share: number;
  depends: boolean;
}

export interface ModuleFacts {
  windowFrom: string;
  windowTo: string;
  modules: FactsModule[];
  bugRule: string;
  bugsMeasured: boolean;
  /** null: the note holds no co-change block. */
  cochange: { minShared: number; changes: number; pairs: FactsPair[] } | null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
const num = (value: unknown): number | null => (typeof value === "number" && Number.isFinite(value) ? value : null);
const count = (value: unknown): number => num(value) ?? 0;
const text = (value: unknown): string => (typeof value === "string" ? value : "");
const share = (value: unknown): number | null => {
  const n = num(value);
  return n === null ? null : Math.min(1, Math.max(0, n));
};

/** The payload of a module.facts note, or null when it names no module. A field that is missing reads as not measured. */
export function parseModuleFacts(payload: unknown): ModuleFacts | null {
  if (!isRecord(payload) || !Array.isArray(payload.modules)) return null;
  const modules: FactsModule[] = payload.modules
    .filter(isRecord)
    .map((raw) => ({
      module: text(raw.module),
      files: count(raw.files),
      loc: num(raw.loc),
      tested_files: num(raw.tested_files),
      tested_share: share(raw.tested_share),
      one_author_files: num(raw.one_author_files),
      one_author_share: share(raw.one_author_share),
      changes: count(raw.changes),
      bug_fixes: num(raw.bug_fixes),
      bug_fixes_per_kloc: num(raw.bug_fixes_per_kloc),
      review_prs: count(raw.review_prs),
      thin_prs: count(raw.thin_prs),
      thin_share: share(raw.thin_share),
    }))
    .filter((row) => row.module.length > 0);
  if (modules.length === 0) return null;
  const raw = isRecord(payload.cochange) ? payload.cochange : null;
  const pairs: FactsPair[] = raw && Array.isArray(raw.pairs)
    ? raw.pairs
        .filter(isRecord)
        .map((pair) => ({ a: text(pair.a), b: text(pair.b), shared: count(pair.shared), share: share(pair.share) ?? 0, depends: pair.depends === true }))
        .filter((pair) => pair.a.length > 0 && pair.b.length > 0 && pair.a !== pair.b && pair.shared > 0)
    : [];
  return {
    windowFrom: text(payload.window_from),
    windowTo: text(payload.window_to),
    modules,
    bugRule: text(payload.bug_rule),
    bugsMeasured: payload.bugs_measured === true,
    cochange: raw ? { minShared: count(raw.min_shared), changes: count(raw.changes), pairs } : null,
  };
}

const INT = new Intl.NumberFormat("en-US");
const ONE = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1, minimumFractionDigits: 1 });
const percent = (value: number) => `${Math.round(value * 100)}%`;
const plural = (n: number, word: string, many = `${word}s`) => `${INT.format(n)} ${n === 1 ? word : many}`;

/** "2026-11-28" from an ISO time, or "" when it is not one. */
export function day(value: string): string {
  const time = Date.parse(value);
  return Number.isNaN(time) ? "" : new Date(time).toISOString().slice(0, 10);
}

/** "from 2025-11-28 to 2026-11-28", or "in the twelve months before the snapshot" when the note names no window. */
export function windowWords(facts: Pick<ModuleFacts, "windowFrom" | "windowTo">): string {
  const from = day(facts.windowFrom);
  const to = day(facts.windowTo);
  return from && to ? `from ${from} to ${to}` : "in the twelve months before the snapshot";
}

interface MeasureSpec {
  id: MeasureId;
  label: string;
  value: (row: FactsModule) => number | null;
  /** The value as the table and the legend show it. */
  show: (value: number) => string;
  /** The raw counts behind the value, for the title of a cell. */
  counts: (row: FactsModule) => string;
  sentence: (facts: ModuleFacts) => string;
}

export const MEASURES: readonly MeasureSpec[] = [
  {
    id: "untested",
    label: "Without a test",
    value: (row) => (row.tested_share === null ? null : 1 - row.tested_share),
    show: percent,
    counts: (row) => `${INT.format(Math.max(0, row.files - (row.tested_files ?? 0)))} of ${plural(row.files, "file")} without a test`,
    sentence: () => "Share of the production files that no test imports or calls over HTTP, at this snapshot.",
  },
  {
    id: "one_author",
    label: "One author",
    value: (row) => row.one_author_share,
    show: percent,
    counts: (row) => `${INT.format(row.one_author_files ?? 0)} of ${plural(row.files, "file")} with one author`,
    sentence: (facts) => `Share of the production files that only one person changed, ${windowWords(facts)}.`,
  },
  {
    id: "bugs",
    label: "Bug fixes",
    value: (row) => row.bug_fixes_per_kloc,
    show: (value) => ONE.format(value),
    counts: (row) => `${plural(row.bug_fixes ?? 0, "bug fix", "bug fixes")} in ${plural(row.loc ?? 0, "line")} of code`,
    sentence: (facts) =>
      `Merged bug fixes per 1,000 lines of code, ${windowWords(facts)}.${facts.bugRule ? ` ${facts.bugRule.trim().replace(/\.?$/, ".")}` : ""}`,
  },
  {
    id: "thin",
    label: "Thin review",
    value: (row) => row.thin_share,
    show: percent,
    counts: (row) => `${INT.format(row.thin_prs)} of ${plural(row.review_prs, "reviewed pull request")} thinly reviewed`,
    sentence: (facts) =>
      `Share of the merged pull requests by people, ${windowWords(facts)}, that had a thin review. A module with fewer than 5 reviewed pull requests has no value.`,
  },
];

const byId = new Map(MEASURES.map((spec) => [spec.id, spec]));

/** The measures with a value for at least one module, in the order of the switch. */
export function offeredMeasures(facts: ModuleFacts): MeasureId[] {
  return MEASURES.filter((spec) => facts.modules.some((row) => spec.value(row) !== null)).map((spec) => spec.id);
}

/** The colour the address asks for, when the note offers it; otherwise the structure. */
export function parseColour(value: string | undefined, offered: readonly MeasureId[]): ColourBy {
  return offered.includes(value as MeasureId) ? (value as MeasureId) : "structure";
}

/** The chords the address asks for, when the note has pairs to draw; otherwise the uses. */
export function parseChords(value: string | undefined, facts: ModuleFacts): ChordsBy {
  return value === "cochange" && (facts.cochange?.pairs.length ?? 0) > 0 ? "cochange" : "uses";
}

export const measureLabel = (id: MeasureId): string => byId.get(id)?.label ?? id;

/** One module as the chosen measure colours it. */
export interface MeasureCell {
  /** null: not measured for this module. */
  value: number | null;
  /** The value as text, or "not measured". */
  shown: string;
  /** The raw counts, for the title of a cell. */
  counts: string;
  /** 0..1 on the scale from the lowest to the highest value, or null. */
  level: number | null;
}

export interface MeasureView {
  id: MeasureId;
  label: string;
  sentence: string;
  /** The lowest and the highest value as text, "" when no module has one. */
  low: string;
  high: string;
  /** Aligned with the module names given. */
  cells: MeasureCell[];
  /** What Checky reads of the colours (docs/adr/0301). */
  summary: string;
}

/** The chosen measure for the given module names, in their order. A name the note lacks is not measured. */
export function measureView(facts: ModuleFacts, id: MeasureId, names: readonly string[]): MeasureView {
  const spec = byId.get(id)!;
  const rows = new Map(facts.modules.map((row) => [row.module, row]));
  const values = names.map((name) => {
    const row = rows.get(name);
    return row ? spec.value(row) : null;
  });
  const known = values.filter((value): value is number => value !== null);
  const min = known.length > 0 ? Math.min(...known) : 0;
  const max = known.length > 0 ? Math.max(...known) : 0;
  const cells = names.map((name, at) => {
    const row = rows.get(name);
    const value = values[at] ?? null;
    return {
      value,
      shown: value === null ? "not measured" : spec.show(value),
      counts: row && value !== null ? spec.counts(row) : "not measured",
      // One value for all: every mark gets the middle of the scale.
      level: value === null ? null : max > min ? (value - min) / (max - min) : 0.5,
    };
  });
  const ranked = names.map((name, at) => ({ name, value: values[at] ?? null })).filter((item): item is { name: string; value: number } => item.value !== null);
  const label = spec.label.toLowerCase();
  const summary = joinClauses([
    ranked.length > 0 ? `highest ${label}: ${topList(ranked, 3, spec.show)}` : `${label}: not measured`,
    `${ranked.length} of ${names.length} modules measured`,
    ranked.length > 0 ? `range ${spec.show(min)} to ${spec.show(max)}` : "",
  ].filter((clause) => clause !== ""));
  return { id, label: spec.label, sentence: spec.sentence(facts), low: known.length > 0 ? spec.show(min) : "", high: known.length > 0 ? spec.show(max) : "", cells, summary };
}

/** Pairs as edges of the map: [index of a, index of b, shared changes], with their tone and words. Pairs of unknown modules are left out. */
export function pairEdges(facts: ModuleFacts, names: readonly string[]): { edges: [number, number, number][]; loose: boolean[]; detail: string[] } {
  const position = new Map(names.map((name, index) => [name, index]));
  const edges: [number, number, number][] = [];
  const loose: boolean[] = [];
  const detail: string[] = [];
  const pairs = [...(facts.cochange?.pairs ?? [])].sort((x, y) => x.a.localeCompare(y.a) || x.b.localeCompare(y.b));
  for (const pair of pairs) {
    const a = position.get(pair.a);
    const b = position.get(pair.b);
    if (a === undefined || b === undefined) continue;
    edges.push([a, b, pair.shared]);
    loose.push(!pair.depends);
    detail.push(`${plural(pair.shared, "shared change")} · ${percent(pair.share)} of the less changed one${pair.depends ? "" : " · neither uses the other"}`);
  }
  return { edges, loose, detail };
}

/** The strongest pairs that change together although neither module uses the other. */
export function loosePairs(facts: ModuleFacts, names: readonly string[], limit = 10): FactsPair[] {
  const known = new Set(names);
  return (facts.cochange?.pairs ?? [])
    .filter((pair) => !pair.depends && known.has(pair.a) && known.has(pair.b))
    .sort((x, y) => y.shared - x.shared || x.a.localeCompare(y.a) || x.b.localeCompare(y.b))
    .slice(0, limit);
}

export function loosePairsSummary(pairs: readonly FactsPair[]): string {
  if (pairs.length === 0) return "no pair without a dependency";
  return joinClauses([
    `most shared changes without a dependency: ${topList(pairs.map((pair) => ({ name: `${pair.a} and ${pair.b}`, value: pair.shared })), 3)}`,
    `${plural(pairs.length, "pair")} shown`,
  ]);
}

export const shareText = percent;

/** What the map draws from the note: the switches it offers, the chosen colours and the chosen chords. Sent to the canvas. */
export interface MapOverlay {
  /** Id of the module.facts note. */
  note: string;
  colour: ColourBy;
  chords: ChordsBy;
  offered: MeasureId[];
  /** The note holds pairs that change together. */
  cochange: boolean;
  /** The chosen measure, its cells aligned with the nodes of the map. null for the structure. */
  measure: MeasureView | null;
  /** The pairs as edges of the map, when the chords show what changes together. */
  pairs: ReturnType<typeof pairEdges> | null;
  /** The ten strongest pairs without a dependency, when the chords show what changes together. */
  loose: FactsPair[];
  /** "from 2025-11-28 to 2026-11-28" */
  window: string;
}

/** The overlay of the map for its module names (in the order of its nodes) and the two params of the address. */
export function buildOverlay(facts: ModuleFacts, note: string, names: readonly string[], colourParam: string | undefined, chordsParam: string | undefined): MapOverlay {
  const offered = offeredMeasures(facts);
  const colour = parseColour(colourParam, offered);
  const chords = parseChords(chordsParam, facts);
  return {
    note,
    colour,
    chords,
    offered,
    cochange: (facts.cochange?.pairs.length ?? 0) > 0,
    measure: colour === "structure" ? null : measureView(facts, colour, names),
    pairs: chords === "cochange" ? pairEdges(facts, names) : null,
    loose: chords === "cochange" ? loosePairs(facts, names) : [],
    window: windowWords(facts),
  };
}
