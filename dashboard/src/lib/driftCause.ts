import { num, rec, recList, str } from "./payload";

// The change behind a difference: the drift.cause note of a pair. Its thinker runs git blame on the import
// lines of each new usage and each changed import at the later snapshot, limited to the commits after the
// earlier one, and names the changes that last touched those lines. This file reads the payload; it loads
// nothing, so a test can run it.

/** Drift item types whose differences can name the change behind them: their locations are import lines. */
export const CAUSE_TYPES: readonly string[] = ["new_usage", "edge_targets"];

export interface CauseEntry {
  /** "pr:14808" or "commit:<sha12>". */
  change: string;
  pr: number | null;
  title: string;
  mergedAt: string;
  /** How many of the item's import lines this change last touched. */
  lines: number;
}

export interface DriftCauses {
  /** How the causes were measured, in one plain sentence. */
  method: string;
  /** Differences of the pair with at least one code location. */
  asked: number;
  /** Of them, the ones with at least one change after the earlier snapshot. */
  found: number;
  /** The changes per drift item id, the change with the most lines first. */
  items: ReadonlyMap<string, readonly CauseEntry[]>;
}

/** The shape of a note this module reads: the fields of a board note it needs. */
interface CauseNote {
  frame: string;
  payload: Record<string, unknown>;
}

/** At most this many changes per difference, as the thinker writes them. */
const MAX_ENTRIES = 5;

function entryOf(raw: Record<string, unknown>): CauseEntry | null {
  const change = str(raw.change);
  if (!change) return null;
  const fromId = change.startsWith("pr:") ? Number.parseInt(change.slice(3), 10) : Number.NaN;
  const pr = num(raw.pr) ?? (Number.isFinite(fromId) ? fromId : null);
  return { change, pr, title: str(raw.title), mergedAt: str(raw.merged_at), lines: Math.max(0, num(raw.lines) ?? 0) };
}

/** The payload of a drift.cause note, or null when it holds no usable entry. */
export function parseDriftCause(payload: unknown): DriftCauses | null {
  const data = rec(payload);
  const items = new Map<string, CauseEntry[]>();
  for (const [id, value] of Object.entries(rec(data.items))) {
    const entries = recList(value)
      .map(entryOf)
      .filter((entry): entry is CauseEntry => entry !== null)
      .sort((a, b) => b.lines - a.lines)
      .slice(0, MAX_ENTRIES);
    if (entries.length > 0) items.set(id, entries);
  }
  if (items.size === 0) return null;
  return { method: str(data.method), asked: num(data.asked) ?? 0, found: num(data.found) ?? items.size, items };
}

/**
 * The note of one exported pair. A period added up from steps has no frame and no note of its own,
 * so it gets none: its items belong to other comparisons.
 */
export function pickCauseNote<T extends CauseNote>(notes: readonly T[], pair: { frame: string; fromCommit: string; toCommit: string }): T | null {
  if (!pair.frame) return null;
  return (
    notes.find((note) => note.frame === pair.frame) ??
    notes.find((note) => pair.fromCommit !== "" && str(note.payload.from_commit) === pair.fromCommit && str(note.payload.to_commit) === pair.toCommit) ??
    null
  );
}

/** "#14808", or "commit c37be4d" for a change without a pull request. */
export function causeName(entry: CauseEntry): string {
  if (entry.pr !== null) return `#${entry.pr}`;
  const [kind, id = ""] = entry.change.split(":");
  return kind === "commit" ? `commit ${id.slice(0, 7)}` : entry.change;
}

/** The pull request on GitHub, or the commit for a change without one. Null without a GitHub repository. */
export function causeUrl(github: string | undefined, entry: CauseEntry): string | null {
  if (!github) return null;
  if (entry.pr !== null) return `https://github.com/${github}/pull/${entry.pr}`;
  const [kind, sha = ""] = entry.change.split(":");
  return kind === "commit" && /^[0-9a-f]{7,40}$/.test(sha) ? `https://github.com/${github}/commit/${sha}` : null;
}

/** "Last touched 3 of its import lines", for the title of a link. */
export function causeLines(entry: CauseEntry): string {
  return entry.lines > 0 ? `Last touched ${entry.lines} ${entry.lines === 1 ? "import line" : "import lines"} of this difference` : "Last touched an import line of this difference";
}

/**
 * The sentence of one group, or "" when the group has no difference that could name a change.
 * Only the exported items count: "31 of 37 name the change that introduced them".
 */
export function coverageSentence(causes: DriftCauses | null, items: readonly { note: { id: string }; type: string }[]): string {
  if (!causes) return "";
  const asked = items.filter((item) => CAUSE_TYPES.includes(item.type));
  if (asked.length === 0) return "";
  const named = asked.filter((item) => causes.items.has(item.note.id)).length;
  if (asked.length === 1) return named === 1 ? "It names the change that introduced it." : "It names no change that introduced it.";
  if (named === asked.length) return `All ${asked.length} name the change that introduced them.`;
  return `${named} of ${asked.length} name the change that introduced them.`;
}
