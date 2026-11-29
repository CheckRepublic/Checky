// The word shown next to a score, for example "High" under "Score 31".
//
// The stored score is a number from 0 to 1. Every view prints it times 100, as a whole number from 0 to 100:
// "90" reads as very high at a glance, "0.90" does not (docs/adr/0322).
//
// The cut-offs are fixed constants on purpose. The word is read off the score after the ranking has placed
// the finding, so it can never move a finding up or down. Cut-offs taken from the data (percentiles, the top
// tenth of this repo) would give the same score a different word in another repo or after a new commit, and
// the word would then say something about the other findings instead of about this one.
//
// score = severity x reach x activity x confidence, each factor 0..1 (config/ranking.yaml, ADR 0024). A score
// s means the four factors average about s^(1/4) on a geometric mean, which is what the cut-offs follow:
//   0.50 -> every factor around 0.84, for example a hotspot with near-top reach and activity
//   0.25 -> around 0.71
//   0.10 -> around 0.56, the level a finding with one factor left at the default 0.5 can just reach
// In the analyses of 2026-11-28 this gives Kafka at head about 9 / 36 / 101 / 58 findings per band, so no
// band is empty and the top one stays rare.

export interface ScoreBand {
  /** The lowest stored score (0 to 1) that still gets this word, compared in hundredths. */
  min: number;
  label: string;
}

/** Highest band first. The last band starts at 0, so every finite score has a word. */
export const SCORE_BANDS: readonly ScoreBand[] = [
  { min: 0.5, label: "Very high" },
  { min: 0.25, label: "High" },
  { min: 0.1, label: "Medium" },
  { min: 0, label: "Low" },
];

/** The score in hundredths: the stored 0.9 is 90. The resolution every view prints and compares it at. */
export function scorePoints(score: number): number {
  return Math.round(score * 100);
}

/** The score as every view prints it: a whole number from 0 to 100. */
export function formatScore(score: number): string {
  return String(scorePoints(score));
}

/**
 * The band of a score. It compares the whole number the reader sees, so "50" never sits next to
 * "High" because the stored score was 0.4996. null for a score that is not a finite number.
 */
export function scoreBand(score: number): ScoreBand | null {
  if (!Number.isFinite(score)) return null;
  const shown = scorePoints(score);
  return SCORE_BANDS.find((band) => shown >= scorePoints(band.min)) ?? SCORE_BANDS[SCORE_BANDS.length - 1]!;
}
