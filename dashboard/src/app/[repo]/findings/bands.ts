import { SCORE_BANDS, scoreBand, scorePoints, type ScoreBand } from "@/lib/scoreBand";

/** The search param that holds the lowest band the list shows. */
export const BAND_PARAM = "band";

/** The value of the band param: "Very high" becomes "very-high". */
export const bandId = (band: ScoreBand): string => band.label.toLowerCase().replace(/\s+/g, "-");

/**
 * The band the param names, or null for "all". The lowest band starts at 0 and so means "all" as well;
 * it is read as null, so `?band=low` and no param give the same page and the same links.
 */
export function parseBand(value: string | undefined): ScoreBand | null {
  const band = SCORE_BANDS.find((entry) => bandId(entry) === value);
  return band && band.min > 0 ? band : null;
}

/** "high and above", or just "very high" for the top band. */
export function bandRangeLabel(band: ScoreBand): string {
  const word = band.label.toLowerCase();
  return band === SCORE_BANDS[0] ? word : `${word} and above`;
}

/**
 * True when the score reaches the band. It goes through scoreBand, which compares the two-decimal value
 * the reader sees, so the list, the chart and the badge on each card can never disagree at a cut-off.
 */
export function reaches(score: number | null, band: ScoreBand | null): boolean {
  if (!band) return true;
  if (score === null) return false;
  const own = scoreBand(score);
  return own !== null && own.min >= band.min;
}

/** Counts per band, highest band first, in the order of SCORE_BANDS. */
export function bandCounts(scores: readonly (number | null)[]): number[] {
  const counts = SCORE_BANDS.map(() => 0);
  for (const score of scores) {
    if (score === null) continue;
    const band = scoreBand(score);
    if (band) counts[SCORE_BANDS.indexOf(band)]! += 1;
  }
  return counts;
}

/**
 * A sentence on how the scores spread over the bands, for example "45 score high or very high
 * (9 very high), the rest are mostly medium." null when there is no score to read.
 */
export function distributionSentence(counts: readonly number[]): string | null {
  const [veryHigh = 0, high = 0, medium = 0, low = 0] = counts;
  const total = veryHigh + high + medium + low;
  if (total === 0) return null;
  if (total === 1) return `It scores ${SCORE_BANDS[counts.findIndex((count) => count > 0)]!.label.toLowerCase()}.`;
  const top = veryHigh + high;
  if (veryHigh === total) return `All ${total} score very high.`;
  const ofThem = veryHigh > 0 ? ` (${veryHigh} very high)` : "";
  if (top === total) return veryHigh === 0 ? `All ${total} score high.` : `All ${total} score high or very high${ofThem}.`;
  const rest = medium === low ? "split evenly between medium and low" : medium === 0 ? "low" : low === 0 ? "medium" : `mostly ${medium > low ? "medium" : "low"}`;
  if (top === 0) return `None scores high or very high, ${medium === low ? "they" : "they are"} ${rest}.`;
  return `${top} ${top === 1 ? "scores" : "score"} high or very high${ofThem}, the rest ${medium === low ? "" : "are "}${rest}.`;
}

/** The score as hundredths, the resolution every view prints it at. */
export const hundredths = (score: number): number => scorePoints(score);

/** The search param of a free score range, for example `score=0.20..0.45`. It wins over `band`. */
export const RANGE_PARAM = "score";

/** A score range in hundredths, both ends included, the resolution every view prints a score at. */
export interface ScoreRange {
  lo: number;
  hi: number;
}

/** Reads `0.20..0.45` as { lo: 20, hi: 45 }. Ends out of order are swapped, anything else is null. */
export function parseRange(value: string | undefined): ScoreRange | null {
  const match = /^(\d+(?:\.\d+)?)\.\.(\d+(?:\.\d+)?)$/.exec(value ?? "");
  if (!match) return null;
  const [a, b] = [Number(match[1]), Number(match[2])].map((end) => Math.min(100, Math.max(0, Math.round(end * 100))));
  return { lo: Math.min(a!, b!), hi: Math.max(a!, b!) };
}

/** The address keeps the stored form of a score, so links from before still work. */
const asParam = (at: number): string => (at / 100).toFixed(2);

export const rangeParam = (range: ScoreRange): string => `${asParam(range.lo)}..${asParam(range.hi)}`;

/** "20 to 45": the range as the views print scores. */
export const rangeLabel = (range: ScoreRange): string => `${range.lo} to ${range.hi}`;

/** True when the printed score lies in the range. */
export function inRange(score: number | null, range: ScoreRange): boolean {
  if (score === null || !Number.isFinite(score)) return false;
  const at = hundredths(score);
  return at >= range.lo && at <= range.hi;
}
