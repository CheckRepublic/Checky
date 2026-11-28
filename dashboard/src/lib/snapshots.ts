import { headSnapshot } from "./format";
import type { Manifest, Snapshot } from "./types";

// A snapshot is one analysed state of the code. Views take its label, for example "t0" or "head".

export const SNAPSHOT_PARAM = "snapshot";

/** The first value of a search param, or undefined. */
export function firstParam(value: string | string[] | null | undefined): string | undefined {
  const single = Array.isArray(value) ? value[0] : value;
  return typeof single === "string" && single.length > 0 ? single : undefined;
}

/** The snapshot with the given label. Without a label, or with an unknown one: the newest snapshot. */
export function pickSnapshot(manifest: Manifest | null, label?: string | null): Snapshot | null {
  if (!manifest) return null;
  const named = label ? manifest.snapshots.find((snapshot) => snapshot.label === label) : undefined;
  return named ?? headSnapshot(manifest);
}

/**
 * The key snapshot before the given one, for a comparison. The manifest lists the snapshots in the order
 * of the analysis. Two snapshots can share a date (the commits before and after one pull request), so the
 * list is not sorted again here.
 */
export function previousSnapshot(manifest: Manifest | null, current: Snapshot | null): Snapshot | null {
  if (!manifest || !current) return null;
  const index = manifest.snapshots.findIndex((snapshot) => snapshot.frame === current.frame);
  return index > 0 ? (manifest.snapshots[index - 1] ?? null) : null;
}

/** Adds or replaces search params of an internal href. An undefined value removes the param. */
export function withParams(href: string, params: Record<string, string | undefined>): string {
  const [pathAndQuery = "", hash] = href.split("#");
  const [pathname = "", queryString] = pathAndQuery.split("?");
  const search = new URLSearchParams(queryString ?? "");
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === "") search.delete(key);
    else search.set(key, value);
  }
  const text = search.toString();
  return `${pathname}${text ? `?${text}` : ""}${hash ? `#${hash}` : ""}`;
}
