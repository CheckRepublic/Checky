import { formatNumber } from "@/components/views/values";
import type { DriftItem, PairInfo } from "@/lib/drift";
import { formatInt } from "@/lib/format";
import { num, str, strList, type CodeLocation } from "@/lib/payload";

export const linkSmall = "text-[13px] whitespace-nowrap";
export const measureClass = "font-mono text-xs text-muted-foreground [overflow-wrap:anywhere]";
// Row titles are the content of the list, so they read as text and only turn into a link on hover.
export const titleLink = "text-[13px] leading-snug font-semibold text-foreground [overflow-wrap:anywhere] hover:text-primary hover:underline";

/** What the page has expanded, all of it in search params so a link can restore it. */
export interface DriftState {
  repo: string;
  pair: string;
  scope?: "all" | "changes";
  show: string;
  api: string;
}

/** An address of this page that keeps the pair and changes what is expanded. */
export function driftHref(state: DriftState, change: { show?: string; api?: string }, anchor: string): string {
  const params = new URLSearchParams({ pair: state.pair });
  if (state.scope) params.set("graph", state.scope);
  const show = "show" in change ? change.show : state.show;
  const api = "api" in change ? change.api : state.api;
  if (show) params.set("show", show);
  if (api) params.set("api", api);
  return `/${state.repo}/drift?${params.toString()}#${anchor}`;
}

/** "1 difference", "12 differences". */
export const counted = (count: number, one: string, many: string) => `${formatInt(count)} ${count === 1 ? one : many}`;

/** A verdict of the decision model in plain words, with the urgency tone of its chip. */
export const VERDICT_READING: Record<string, { label: string; tone: "success" | "warning" | "danger" | "neutral" }> = {
  intended: { label: "planned", tone: "success" },
  incidental: { label: "not planned", tone: "warning" },
  against_goal: { label: "against the goal", tone: "danger" },
  goal_unknown: { label: "unclear", tone: "neutral" },
};
export const UNCLEAR = { label: "unclear", tone: "neutral" } as const;

export const DIRECTION_READING = {
  worse: { label: "worse", tone: "danger" },
  better: { label: "better", tone: "success" },
  neutral: { label: "just different", tone: "neutral" },
} as const;

// Spelled out: Intl gives "Sept" in some locales, and the page should read the same everywhere.
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "28 Feb 2025", or "" for a missing or broken date. */
export function dayDate(value: string | null | undefined): string {
  const time = Date.parse(value ?? "");
  if (Number.isNaN(time)) return "";
  const date = new Date(time);
  return `${date.getUTCDate()} ${MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
}

/** "Feb 2025", or "" for a missing or broken date. */
export function monthDate(value: string | null | undefined): string {
  const time = Date.parse(value ?? "");
  if (Number.isNaN(time)) return "";
  const date = new Date(time);
  return `${MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
}

/** Lines of a removed thing exist at the earlier commit only. */
export function commitOf(item: DriftItem, pair: PairInfo): string {
  const before = item.type === "edge_removed" || item.type === "api_removed" || item.type === "cycle_removed";
  // In a range of summed steps the item belongs to one step, whose commits its note names.
  const own = str(item.note.payload[before ? "from_commit" : "to_commit"]);
  return own || (before ? pair.fromCommit : pair.toCommit);
}

/** The step an item belongs to, in a range of summed steps: "2024-07 to 2024-10". Empty for an exported pair. */
export const stepName = (item: DriftItem, names: ReadonlyMap<string, string> | undefined) => names?.get(item.note.frame) ?? "";

/** The quiet line that names the step of an item in a summed range. */
export const stepClass = "text-xs text-faint";

/**
 * Code places of an item. Endpoint and hotspot items name their file in the measures only, so that
 * file stands in when the item has no locations.
 */
export function placesOf(item: DriftItem): CodeLocation[] {
  if (item.locations.length > 0) return item.locations;
  const file = str(item.measures.file) || str(item.measures.path);
  const line = num(item.measures.line);
  return file && !file.startsWith("/") ? [{ path: file, start: line, end: line, role: "" }] : [];
}

export const tail = (path: string, parts = 2) => path.split("/").slice(-parts).join("/");

/** The numbers behind one drift item that its title does not state, as one line. */
export function measureLine(item: DriftItem): string {
  const m = item.measures;
  const value = (key: string) => {
    const number = num(m[key]);
    return number === null ? "?" : formatNumber(number);
  };
  switch (item.type) {
    case "new_usage":
      return `${value("weight_after")} references`;
    case "edge_removed":
      return `${value("weight_before")} references before`;
    case "edge_weight":
      return "";
    case "edge_targets":
      return `${value("weight_before")} references before, ${value("weight_after")} now`;
    case "cycle_added":
    case "cycle_removed": {
      const moved = strList(m.joined).length || strList(m.left).length;
      return `${strList(m.modules).length} modules${moved ? `, ${moved} ${item.type === "cycle_added" ? "joined" : "left"}` : ""}`;
    }
    case "cycle_merged":
    case "cycle_split": {
      // one list of modules per cycle on each side
      const cycles = (key: string) => (Array.isArray(m[key]) ? (m[key] as unknown[]).length : 0);
      const moved = item.type === "cycle_merged" ? strList(m.joined).length : strList(m.left).length;
      return `${cycles("modules_before")} ${cycles("modules_before") === 1 ? "cycle" : "cycles"} before, ${cycles("modules_after")} now${moved ? `, ${moved} ${item.type === "cycle_merged" ? "joined" : "left all cycles"}` : ""}`;
    }
    case "metric_delta": {
      // a metric that is not defined at one snapshot has no value there and no change in percent
      const side = (key: string) => (num(m[key]) === null ? "not defined" : value(key));
      const relative = num(m.relative);
      return `${str(m.metric)}: ${side("before")} to ${side("after")}${relative !== null ? ` (${relative > 0 ? "+" : ""}${Math.round(relative * 100)}%)` : ""}`;
    }
    case "api_path_unresolved":
      return `${value("count_before")} entries before, ${value("count_after")} now`;
    case "hotspot_emerging":
      return `hotspot value ${value("before")} to ${value("after")}`;
    default:
      return "";
  }
}
