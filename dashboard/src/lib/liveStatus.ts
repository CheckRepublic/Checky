import type { ProviderBudget } from "./types";

/** The status file of a repo, as the runner writes it (src/checky/runner/status.py and runner.py). */
export interface LiveStatus {
  state: "running" | "idle";
  /** The command that started the round: run, watch, once, ask, review. */
  source: string;
  round_started_at: string;
  finished_at: string | null;
  updated_at: string;
  /** Which pass over the thinkers this is. A second pass runs what the first one fed. */
  round: number;
  step: number;
  steps: number;
  /** Runs executed in this round so far, and what they cost. */
  ran: number;
  cost_usd: number;
  /** Seconds between two rounds of the watcher. */
  interval?: number | null;
  current: { thinker: string; frame: string; frame_key: string; started_at: string; done: number | null; total: number | null; cost_usd: number } | null;
  last?: { thinker: string; frame: string; frame_key: string; status: string };
  budget?: Record<string, ProviderBudget>;
}

/** A running round that wrote nothing for this long is taken for dead: the process was killed. */
export const SILENT_AFTER_MS = 10 * 60 * 1000;

export function parseLiveStatus(text: string): LiveStatus | null {
  try {
    const data: unknown = JSON.parse(text);
    if (typeof data !== "object" || data === null) return null;
    const status = data as Partial<LiveStatus>;
    return typeof status.updated_at === "string" && (status.state === "running" || status.state === "idle") ? (status as LiveStatus) : null;
  } catch {
    return null;
  }
}
