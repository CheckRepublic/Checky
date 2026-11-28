// The data of a chart in a few words, for Checky (docs/adr/0301). A chart root carries one in
// data-checky-data, computed from the data it draws; checkyBoxes.ts reads it, so Checky can say something
// about a curve whose pixels he cannot read. Nothing is imported, so the tests run the helpers in Node.
//
// A summary is clauses joined by "; ". The first clause is the most notable fact (the peak of a line, the
// largest bars), so it is the one his sentence about the box can take. No ". " inside: the summary must
// fit into one sentence.

/** The most a summary may be long, in characters. */
export const MAX_SUMMARY = 200;

/** One point of a line: `at` is its position as the reader sees it ("12 Nov", "Q3 2025"). */
export interface SeriesPoint {
  at: string;
  value: number;
}

/** One bar, tile or row of a ranking. */
export interface Ranked {
  name: string;
  value: number;
}

type Format = (value: number) => string;

const EN = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
const EN_ONE = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });

/** 8, 8.5, 0.69, 12,345.7: fixed en-US, so the server and the browser write the same text. */
export function plainNumber(value: number): string {
  return (Math.abs(value) < 10 ? EN : EN_ONE).format(value);
}

/** "1 change", "3 changes". */
export function counted(count: number, word: string, many = `${word}s`): string {
  return `${plainNumber(count)} ${count === 1 ? word : many}`;
}

function cutAtWord(text: string, max: number): string {
  if (text.length <= max) return text;
  const head = text.slice(0, max - 1);
  return `${head.slice(0, Math.max(head.lastIndexOf(" "), 1)).replace(/[\s,;:]+$/, "")}…`;
}

/** The clauses joined by "; " as long as they fit. The first one always comes, cut at a word when it alone is too long. */
export function joinClauses(clauses: readonly string[], max = MAX_SUMMARY): string {
  const parts = clauses.map((clause) => clause.replace(/\s+/g, " ").replace(/\.\s/g, ", ").trim()).filter(Boolean);
  let text = "";
  for (const part of parts) {
    const next = text ? `${text}; ${part}` : part;
    if (next.length > max) return text || cutAtWord(part, max);
    text = next;
  }
  return text;
}

/** The newest point with this value, and how often the value comes. */
function latest(points: readonly SeriesPoint[], value: number): { at: string; times: number } {
  const same = points.filter((point) => point.value === value);
  return { at: same.at(-1)?.at ?? "", times: same.length };
}

/**
 * A line or a spark: its highest point first, then where it started and ended, its lowest point and its
 * average. "Merged changes: highest 8 on 12 Nov; 1 on 7 Nov to 6 on 20 Nov; lowest 0 on 9 Nov; average 3.2".
 * `on` is the word before a position: "in" for a quarter.
 */
export function seriesSummary(name: string, points: readonly SeriesPoint[], format: Format = plainNumber, on = "on"): string {
  const first = points[0];
  const last = points.at(-1);
  if (!first || !last) return "";
  const lead = name ? `${name}: ` : "";
  if (points.length === 1) return joinClauses([`${lead}${format(first.value)} ${on} ${first.at}`]);
  const values = points.map((point) => point.value);
  const high = Math.max(...values);
  const low = Math.min(...values);
  if (high === low) return joinClauses([`${lead}${format(high)} at all ${points.length} points`, `from ${first.at} to ${last.at}`]);
  const peak = latest(points, high);
  const dip = latest(points, low);
  const at = (point: { at: string; times: number }) => (point.times > 1 ? `at ${point.times} points, last ${on} ${point.at}` : `${on} ${point.at}`);
  const average = values.reduce((sum, value) => sum + value, 0) / values.length;
  return joinClauses([
    `${lead}highest ${format(high)} ${at(peak)}`,
    `${format(first.value)} ${on} ${first.at} to ${format(last.value)} ${on} ${last.at}`,
    `lowest ${format(low)} ${at(dip)}`,
    // In the unit of the chart: a share is a percentage.
    `average ${format(average)}`,
  ]);
}

/** The largest entries, largest first: "client-sharing 9, exam 7, lecture 5". Equal values keep the order given. */
export function topList(items: readonly Ranked[], count = 3, format: Format = plainNumber): string {
  return [...items]
    .sort((a, b) => b.value - a.value)
    .slice(0, count)
    .map((item) => `${item.name} ${format(item.value)}`)
    .join(", ");
}
