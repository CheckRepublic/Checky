import "server-only";

import { driftCounts, driftItems, pickPair, type Direction, type DriftItem, type PairInfo } from "@/lib/drift";
import type { Manifest, Snapshot } from "@/lib/types";

/** One step between two neighbouring snapshots and the pair of the export that covers it, if any. */
export interface RibbonStep {
  pair: PairInfo | null;
  /** Differences of the step, or null when the export has no pair for it. */
  total: number | null;
}

export interface Counts {
  count: (...types: string[]) => number;
  direction: (wanted: Direction) => number;
  /** False when some number counts only the exported items, not the full measurement. */
  exact: boolean;
  total: number;
}

export interface Period {
  /** The exported pair, or for a range without one, a pair made up from its two snapshots. */
  pair: PairInfo;
  /** Set when the range has no exported pair and its steps are added up. */
  summed: { steps: number; missing: number } | null;
  /** Items of the period, largest first. A summed range leaves out the unresolved-endpoint notes, which belong to one comparison each. */
  items: DriftItem[];
  /** The note of endpoints that could not be resolved, for an exported pair only. */
  unresolved: DriftItem | null;
  counts: Counts;
  /** For a summed range: the step each item belongs to, keyed by the frame of the item's note. */
  stepNames: ReadonlyMap<string, string>;
  steps: RibbonStep[];
  /** The `pair` value that shows the whole history. */
  everything: string;
  /** True when the period runs from the first snapshot to the last. */
  isEverything: boolean;
}

/** How a range of two snapshots is written in the `pair` search param, the same form the exported pairs use. */
export const rangeLabel = (from: string, to: string) => `${from}..${to}`;

function rangeOf(label: string | undefined, snapshots: readonly Snapshot[]): { from: number; to: number } | null {
  if (!label) return null;
  const cut = label.indexOf("..");
  if (cut <= 0) return null;
  const from = snapshots.findIndex((snapshot) => snapshot.label === label.slice(0, cut));
  const to = snapshots.findIndex((snapshot) => snapshot.label === label.slice(cut + 2));
  return from >= 0 && to > from ? { from, to } : null;
}

/**
 * The period the page shows. An exported pair always wins, so every link that worked before opens the
 * same comparison: first by its label, then a `from..to` range whose two snapshots have an exported pair.
 * Any other range of two snapshots adds up the steps between them. Without a usable `pair`, the default
 * key pair.
 */
export async function resolvePeriod(repo: string, manifest: Manifest | null, keyPairs: readonly PairInfo[], allPairs: readonly PairInfo[], wanted: string | undefined): Promise<Period | null> {
  const snapshots = manifest?.all_snapshots ?? [];
  const between = (from: Snapshot | undefined, to: Snapshot | undefined) =>
    from && to ? (allPairs.find((entry) => entry.fromCommit === from.commit && entry.toCommit === to.commit) ?? null) : null;

  // Items are loaded once per pair: the steps of a summed range reuse what their bars loaded.
  const loaded = new Map<string, Promise<DriftItem[]>>();
  const itemsOf = (pair: PairInfo) => {
    let entry = loaded.get(pair.label);
    if (!entry) {
      entry = driftItems(repo, pair);
      loaded.set(pair.label, entry);
    }
    return entry;
  };

  const range = rangeOf(wanted, snapshots);
  let pair = allPairs.find((entry) => entry.label === wanted) ?? (range ? between(snapshots[range.from], snapshots[range.to]) : null);
  const summedRange = pair ? null : range;
  if (!pair && !summedRange) pair = pickPair(keyPairs.length > 0 ? keyPairs : allPairs, wanted);

  const first = snapshots[0];
  const last = snapshots.at(-1);
  const whole = between(first, last);
  const everything = whole?.label ?? (first && last ? rangeLabel(first.label, last.label) : "");

  const stepPairs = snapshots.slice(1).map((to, position) => between(snapshots[position], to));
  const steps = await Promise.all(
    stepPairs.map(async (step): Promise<RibbonStep> => {
      if (!step) return { pair: null, total: null };
      // The manifest counts every pair. Only an older export without counts needs the items.
      const fromManifest = Boolean(manifest?.drift_totals?.[step.frame]);
      return { pair: step, total: driftCounts(manifest, step, fromManifest ? [] : await itemsOf(step)).total };
    }),
  );

  if (summedRange) {
    const from = snapshots[summedRange.from];
    const to = snapshots[summedRange.to];
    if (!from || !to) return null;
    const inside = stepPairs.slice(summedRange.from, summedRange.to);
    const present = inside.filter((step): step is PairInfo => step !== null);
    const lists = await Promise.all(present.map(async (step) => (await itemsOf(step)).filter((item) => item.type !== "api_path_unresolved")));
    const parts = present.map((step, position) => driftCounts(manifest, step, lists[position] ?? []));
    const stepNames = new Map(present.map((step) => [step.frame, `${step.fromLabel} to ${step.toLabel}`]));
    return {
      pair: { label: rangeLabel(from.label, to.label), frame: "", fromCommit: from.commit, toCommit: to.commit, from, to, fromLabel: from.label, toLabel: to.label },
      summed: { steps: inside.length, missing: inside.length - present.length },
      items: lists.flat().sort((a, b) => b.magnitude - a.magnitude || a.note.id.localeCompare(b.note.id)),
      unresolved: null,
      counts: {
        count: (...types) => parts.reduce((sum, part) => sum + part.count(...types), 0),
        direction: (wanted) => parts.reduce((sum, part) => sum + part.direction(wanted), 0),
        exact: parts.every((part) => part.exact),
        total: parts.reduce((sum, part) => sum + part.total, 0),
      },
      stepNames,
      steps,
      everything,
      isEverything: summedRange.from === 0 && summedRange.to === snapshots.length - 1,
    };
  }

  if (!pair) return null;
  const pairItems = await itemsOf(pair);
  const items = pairItems.filter((item) => item.type !== "api_path_unresolved");
  const { count, direction, exact, total } = driftCounts(manifest, pair, items);
  return {
    pair,
    summed: null,
    items,
    unresolved: pairItems.find((item) => item.type === "api_path_unresolved") ?? null,
    counts: { count, direction, exact, total },
    stepNames: new Map(),
    steps,
    everything,
    isEverything: Boolean(first && last && pair.fromCommit === first.commit && pair.toCommit === last.commit),
  };
}
