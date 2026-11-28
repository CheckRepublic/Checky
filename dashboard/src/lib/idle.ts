import type { IdleThinker } from "./types";

/**
 * Why a thinker of the catalogue has nothing to work on, from the inputs it lacks (manifest "idle",
 * docs/adr/0246). Plain sentences per missing kind; a kind without its own sentence says which thinker would
 * write it and whether that one ran.
 */
export function idleReason(entry: IdleThinker): string {
  if (entry.missing.length === 0) return "It has not run on this board yet.";
  return entry.missing.map(({ kind, writers }) => {
    const ran = writers.filter((writer) => writer.ran).map((writer) => writer.thinker);
    if (kind === "drift.changepoint" && ran.length > 0) {
      return "No step of the history stands out enough to be a changepoint, so there is no turning point to derive a decision from.";
    }
    if (kind === "rule" && ran.length > 0) return "No rule between modules is stated for this repository (feed.config found none).";
    if (kind === "adr") {
      return ran.includes("feed.docs")
        ? "The repository has no decision record, and no draft decision was derived."
        : "No decision record was read, and no draft decision was derived.";
    }
    const who = writers.map((writer) => `${writer.thinker}${writer.ran ? " ran and wrote none" : " did not run"}`).join(", ");
    return `No note of kind ${kind}${who ? ` (${who})` : ""}.`;
  }).join(" ");
}
