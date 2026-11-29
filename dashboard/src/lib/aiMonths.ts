import { num, rec, recList, str, strList, type Dict } from "./payload";

// The changes with a visible AI marker per month, from the "ai" block of a work.facts note (the payload
// contract is in the thinker work.facts). This file reads the payload and picks the figures; it loads
// nothing, so a test can run it in Node.

/** Tools drawn as a layer of their own, the most frequent first. Any further tool joins one grey layer. */
export const MAX_TOOLS = 4;

export interface AiMonth {
  /** "2026-10". */
  month: string;
  /** Merged changes of the month with a visible AI marker. */
  changes: number;
  /** Merged changes of the month, marked or not. */
  of: number | null;
  /** changes / of, or null when the month has no merged change. */
  share: number | null;
  /** Marked changes per drawn tool, in the order of `tools`. */
  layers: number[];
  /** Marked changes of the tools after the first MAX_TOOLS, and any that no tool holds. */
  rest: number;
  /** Every tool of the month with its count, for the tooltip, the most first. */
  byTool: { tool: string; count: number }[];
}

export interface AiFigure {
  month: string;
  changes: number;
  of: number | null;
  share: number | null;
}

export interface AiMonths {
  /** The tools drawn as layers, the most frequent first. */
  tools: string[];
  /** Number of tools in the grey layer. */
  restTools: number;
  /** Date of the first marked change. */
  first: string;
  /** One row per month from the month of the first marker to the newest month. */
  rows: AiMonth[];
  /** The newest month is not over: the newest merged change is not on its last day. */
  partialLast: boolean;
  /** Marked changes over all rows. */
  total: number;
  /** The newest full month. */
  newest: AiFigure | null;
  /** Twelve months before `newest`, or the first month with a marker when the history is shorter. */
  earlier: (AiFigure & { yearBefore: boolean }) | null;
  /** The tool with the most markers and its share of all markers. */
  top: { tool: string; count: number; markers: number; share: number } | null;
}

const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/;

/** "2026-10" twelve months back is "2025-10". */
export function shiftMonth(month: string, by: number): string {
  const index = Number(month.slice(0, 4)) * 12 + Number(month.slice(5, 7)) - 1 + by;
  return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, "0")}`;
}

const MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-10" as "Oct 2026", or without the year. */
export function monthLabel(month: string, year = true): string {
  const name = MONTH_NAMES[Number(month.slice(5, 7)) - 1] ?? month;
  return year ? `${name} ${month.slice(0, 4)}` : name;
}

/** The note picked for the page: the one for the whole repository, else the newest. */
export function pickWorkFacts<T extends { frame: string; valid_from: string }>(notes: readonly T[]): T | null {
  const repo = notes.filter((note) => note.frame === "repo");
  const pool = repo.length > 0 ? repo : notes;
  return [...pool].sort((a, b) => b.valid_from.localeCompare(a.valid_from))[0] ?? null;
}

/** True when the date is on the last UTC day of its month. */
function lastDayOfMonth(date: string): boolean {
  const time = Date.parse(date);
  if (Number.isNaN(time)) return false;
  const next = new Date(time + 24 * 60 * 60 * 1000);
  return next.getUTCDate() === 1;
}

/**
 * The marker months of a work.facts payload, or null when the note has no "ai" block, no tool or no marked
 * change: then the page draws no panel. Every field is read defensively, so an older or partial note never throws.
 */
export function readAiMonths(payload: Dict | null | undefined): AiMonths | null {
  const ai = payload ? payload.ai : null;
  if (!ai || typeof ai !== "object") return null;
  const block = rec(ai);
  const named = strList(block.tools).filter(Boolean);

  const all = recList(block.rows)
    .map((row) => {
      const month = str(row.month);
      const changes = num(row.changes);
      if (!MONTH.test(month) || changes === null || changes < 0) return null;
      const counts = rec(row.by_tool);
      const byTool = Object.entries(counts)
        .map(([tool, value]) => ({ tool, count: num(value) ?? 0 }))
        .filter((entry) => entry.count > 0)
        .sort((a, b) => b.count - a.count || a.tool.localeCompare(b.tool));
      const of = num(row.of);
      return { month, changes, of: of !== null && of >= 0 ? of : null, counts, byTool };
    })
    .filter((row): row is NonNullable<typeof row> => row !== null)
    .sort((a, b) => a.month.localeCompare(b.month));

  const total = all.reduce((sum, row) => sum + row.changes, 0);
  if (all.length === 0 || total === 0) return null;

  // Tools by their markers over the whole history; the note's own order breaks a tie.
  const sums = new Map<string, number>();
  for (const row of all) for (const entry of row.byTool) sums.set(entry.tool, (sums.get(entry.tool) ?? 0) + entry.count);
  const order = [...new Set([...named, ...sums.keys()])];
  const ranked = order.filter((tool) => (sums.get(tool) ?? 0) > 0).sort((a, b) => (sums.get(b) ?? 0) - (sums.get(a) ?? 0) || order.indexOf(a) - order.indexOf(b));
  const tools = ranked.slice(0, MAX_TOOLS);

  // The chart starts at the first month with a marked change; the note's own "first" date is only named in the text.
  const startMonth = all.find((row) => row.changes > 0)?.month ?? "";
  const stated = str(block.first);
  // A month the note leaves out is drawn as an empty month, so the bars never skip one.
  const byMonth = new Map(all.map((row) => [row.month, row]));
  const lastMonth = all.at(-1)?.month ?? startMonth;
  const months: string[] = [];
  for (let month = startMonth; month <= lastMonth && months.length < 600; month = shiftMonth(month, 1)) months.push(month);
  const rows: AiMonth[] = months
    .map((month) => byMonth.get(month) ?? { month, changes: 0, of: null, counts: {} as Dict, byTool: [] })
    .map((row) => {
      const layers = tools.map((tool) => num(row.counts[tool]) ?? 0);
      const drawn = layers.reduce((sum, value) => sum + value, 0);
      return {
        month: row.month,
        changes: row.changes,
        of: row.of,
        share: row.of ? Math.min(1, row.changes / row.of) : null,
        layers,
        rest: Math.max(0, row.changes - drawn),
        byTool: row.byTool,
      };
    });

  const last = rows.at(-1);
  const windowTo = payload ? str(payload.window_to) : "";
  const partialLast = Boolean(last) && !(windowTo.slice(0, 7) === last?.month && lastDayOfMonth(windowTo)) && windowTo.slice(0, 7) <= (last?.month ?? "");
  const full = partialLast ? rows.slice(0, -1) : rows;
  const figureOf = (row: AiMonth): AiFigure => ({ month: row.month, changes: row.changes, of: row.of, share: row.share });

  const newestRow = full.at(-1) ?? null;
  let earlier: AiMonths["earlier"] = null;
  if (newestRow) {
    const yearBefore = rows.find((row) => row.month === shiftMonth(newestRow.month, -12));
    const firstRow = rows[0];
    if (yearBefore) earlier = { ...figureOf(yearBefore), yearBefore: true };
    else if (firstRow && firstRow.month < newestRow.month) earlier = { ...figureOf(firstRow), yearBefore: false };
  }

  const topTool = ranked[0];
  const topCount = topTool ? (sums.get(topTool) ?? 0) : 0;
  const markers = [...sums.values()].reduce((sum, value) => sum + value, 0);

  return {
    tools,
    restTools: Math.max(0, ranked.length - tools.length),
    first: stated || startMonth,
    rows,
    partialLast,
    total,
    newest: newestRow ? figureOf(newestRow) : null,
    earlier,
    top: topTool && markers > 0 ? { tool: topTool, count: topCount, markers, share: topCount / markers } : null,
  };
}
