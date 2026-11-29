// The way from the changes of the history to the decisions on the page "Decisions": counts from the
// payload of the adr.coverage note, and the decisions by kind. Pure, so a test can run it without the export.

import { formatInt, formatPercent } from "./format";
import { num } from "./payload";

export interface FunnelStep {
  id: "changes" | "read" | "architecture" | "decisions" | "confirmed";
  /** One short label for the step. */
  label: string;
  value: number;
  /** How the step stands to the one before: "14% of the step before". Empty for the first step. */
  share: string;
  /** The things this step counts were written by a model (the drafts), docs/adr/0109. */
  draft: boolean;
}

export interface Funnel {
  steps: FunnelStep[];
  /** The largest value, which fills the track: every bar is on this one scale. */
  max: number;
  /** Changes the first sort passed on that still wait for the closer reading. */
  waiting: number;
  /** Changes not sorted yet. */
  unsorted: number;
}

const percentOf = (part: number, whole: number) => (whole > 0 ? `${formatPercent(part / whole)} of the step before` : "");

/**
 * The funnel from the payload of adr.coverage. confirmed: the decisions a person confirmed (origin
 * "confirmed"). Null when the payload counts no change, so a page draws nothing.
 */
export function decisionFunnel(payload: Record<string, unknown> | null | undefined, confirmed: number): Funnel | null {
  if (!payload) return null;
  const changes = num(payload.changes) ?? 0;
  if (changes <= 0) return null;
  const sorted = num(payload.sorted) ?? changes;
  const read = num(payload.read) ?? 0;
  const waiting = num(payload.waiting) ?? 0;
  // passed_on is newer than read; an older export holds only read and waiting.
  const passed = num(payload.passed_on) ?? read + waiting;
  const architecture = num(payload.architecture) ?? 0;
  const decisions = num(payload.decisions) ?? 0;
  const steps: FunnelStep[] = [
    { id: "changes", label: "changes in the history", value: changes, share: "", draft: false },
    { id: "read", label: "passed on by the first sort for a closer reading", value: passed, share: percentOf(passed, changes), draft: false },
    { id: "architecture", label: "changes a decision cites", value: architecture, share: percentOf(architecture, passed), draft: false },
    {
      id: "decisions",
      label: "decisions written from them",
      value: decisions,
      share: decisions > 0 && architecture > 0 ? `${(architecture / decisions).toFixed(1)} changes per decision` : "",
      draft: true,
    },
    { id: "confirmed", label: "confirmed by a person", value: Math.max(0, confirmed), share: percentOf(Math.max(0, confirmed), decisions), draft: false },
  ];
  return { steps, max: Math.max(...steps.map((step) => step.value)), waiting, unsorted: Math.max(0, changes - sorted) };
}

/** The four kinds a model gives a derived decision, in the order of the page. */
export const DECISION_KINDS = ["structure", "technology", "convention", "cross-cutting"] as const;

export interface KindBar {
  kind: string;
  count: number;
}

/** Decisions per kind, in the fixed order. Empty when no decision has one of the four kinds. */
export function kindBars(kinds: readonly string[]): KindBar[] {
  const counts = new Map<string, number>(DECISION_KINDS.map((kind) => [kind, 0]));
  for (const kind of kinds) if (counts.has(kind)) counts.set(kind, counts.get(kind)! + 1);
  const bars = [...counts].map(([kind, count]) => ({ kind, count }));
  return bars.some((bar) => bar.count > 0) ? bars : [];
}

/** What a reader and Checky read of the funnel: every step with its number. */
export function funnelSentence(funnel: Funnel): string {
  return funnel.steps.map((step) => `${formatInt(step.value)} ${step.label}${step.share ? ` (${step.share})` : ""}`).join(", ");
}

/** What a reader and Checky read of the kinds. */
export function kindSentence(bars: readonly KindBar[]): string {
  return `decisions by kind: ${bars.map((bar) => `${bar.kind} ${formatInt(bar.count)}`).join(", ")}`;
}
