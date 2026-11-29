import { counted, joinClauses } from "./chartSummary";
import { formatInt, formatPercent } from "./format";
import { isRecord, num, rec, recList, str } from "./payload";
import { formatMinutes } from "./reviewDepth";
import type { Note } from "./types";

// "Size and review of every pull request" on the Team page: the field "reviews" of the one flow.facts note per
// repository. One point per merged pull request of people with a review record in the twelve months up to the
// newest merge: its changed lines, its review comments, whether it was thinly reviewed and how long it was open.
// A point has no number, title or author, so the chart names nobody (docs/adr/0314, 0326). Like harmony.ts this
// module imports nothing server-only, so the node test can run it.

export interface ReviewPoint {
  lines: number;
  comments: number;
  thin: boolean;
  /** Minutes from opening to merge, or null when not known. */
  minutes: number | null;
}

export interface MergeBucket {
  label: string;
  prs: number;
}

export interface ReviewFacts {
  note: Pick<Note, "id">;
  months: number;
  from: string;
  to: string;
  prs: number;
  thin: number;
  points: ReviewPoint[];
  median: number | null;
  p90: number | null;
  /** Empty when the note states no merge time. */
  buckets: MergeBucket[];
}

/** The newest live flow.facts note, the same choice as pickHarmony. */
export function pickFlowFacts(notes: readonly Note[]): Note | null {
  const live = notes.filter((note) => note.status !== "rejected" && note.status !== "superseded");
  return [...live].sort((a, b) => str(b.valid_from).localeCompare(str(a.valid_from)) || a.id.localeCompare(b.id))[0] ?? null;
}

const count = (value: unknown): number | null => {
  const n = num(value);
  return n === null || n < 0 ? null : n;
};

/** The "reviews" part of a flow.facts note. null when the note, the part or its count is missing. */
export function toReviewFacts(note: Note | null): ReviewFacts | null {
  if (!note || !isRecord(note.payload)) return null;
  const reviews = note.payload.reviews;
  if (!isRecord(reviews)) return null;
  const prs = count(reviews.prs);
  if (prs === null) return null;
  const points = recList(reviews.points).flatMap((point): ReviewPoint[] => {
    const lines = count(point.lines);
    const comments = count(point.comments);
    if (lines === null || comments === null) return [];
    return [{ lines, comments, thin: point.thin === true, minutes: count(point.minutes) }];
  });
  const merge = rec(reviews.merge_time);
  const buckets = recList(merge.buckets).flatMap((bucket): MergeBucket[] => {
    const label = str(bucket.label);
    const n = count(bucket.prs);
    return label && n !== null ? [{ label, prs: n }] : [];
  });
  return {
    note: { id: note.id },
    months: count(reviews.months) ?? 12,
    from: str(reviews.from),
    to: str(reviews.to),
    prs,
    thin: Math.min(count(reviews.thin) ?? points.filter((point) => point.thin).length, prs),
    points,
    median: count(merge.median_minutes),
    p90: count(merge.p90_minutes),
    buckets,
  };
}

// ---------------------------------------------------------------------------
// Scales
// ---------------------------------------------------------------------------

/** Changed lines on a log scale. Fewer than one line is drawn at one, so an empty change has a place. */
export const lineScale = (lines: number): number => Math.log10(Math.max(1, lines));

/** The powers of ten from 1 to the first one at or above the most lines: 1, 10, 100, 1,000. */
export function lineTicks(max: number): number[] {
  const top = Math.max(1, Math.ceil(lineScale(max)));
  return Array.from({ length: top + 1 }, (_, power) => 10 ** power);
}

/** Review comments on a square-root scale: 0 has its place, and the few pull requests with many comments do not squeeze the rest. */
export const commentScale = (comments: number): number => Math.sqrt(Math.max(0, comments));

const COMMENT_STEPS = [0, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000];

/** The ticks of the comment axis: 0, then steps up to the first at or above the most comments. At most six. */
export function commentTicks(max: number): number[] {
  const end = COMMENT_STEPS.findIndex((step) => step >= max);
  let steps = end < 0 ? COMMENT_STEPS : COMMENT_STEPS.slice(0, Math.max(end, 1) + 1);
  // Too many steps: keep 0 and the top, and every second step between them, counted from the top.
  while (steps.length > 6) {
    const inner = steps.slice(1, -1).reverse().filter((_, index) => index % 2 === 0).reverse();
    steps = [0, ...inner, steps.at(-1)!];
  }
  return steps;
}

/** "1k" for the axis of lines. */
export function shortLines(value: number): string {
  return value >= 1000 ? `${formatInt(value / 1000)}k` : formatInt(value);
}

// ---------------------------------------------------------------------------
// Words
// ---------------------------------------------------------------------------

/** "12 of 340 (4%)" thinly reviewed. */
export function thinShare(facts: Pick<ReviewFacts, "prs" | "thin">): string {
  return facts.prs > 0 ? formatPercent(facts.thin / facts.prs) : "0%";
}

const median = (values: readonly number[]): number | null => {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid]! : (sorted[mid - 1]! + sorted[mid]!) / 2;
};

/** What the scatter shows, for its aria-label: the count, the thin share, the range of lines and comments. */
export function scatterLabel(facts: ReviewFacts): string {
  const { points } = facts;
  if (points.length === 0) return `No pull request to draw: ${counted(facts.prs, "merged pull request")} with a review record.`;
  const lines = points.map((point) => point.lines);
  const comments = points.map((point) => point.comments);
  const thin = points.filter((point) => point.thin).length;
  const none = comments.filter((value) => value === 0).length;
  return (
    `${counted(points.length, "dot")}, one per merged pull request. ` +
    `Changed lines from ${formatInt(Math.min(...lines))} to ${formatInt(Math.max(...lines))}, median ${formatInt(median(lines) ?? 0)}. ` +
    `Review comments from ${formatInt(Math.min(...comments))} to ${formatInt(Math.max(...comments))}, median ${formatInt(median(comments) ?? 0)}; ${formatInt(none)} with no comment. ` +
    `${formatInt(thin)} thinly reviewed.`
  );
}

/** The merge time buckets in words, for the aria-label of the bars. */
export function bucketsLabel(facts: Pick<ReviewFacts, "buckets" | "median" | "p90">): string {
  const parts = facts.buckets.map((bucket) => `${bucket.label}: ${formatInt(bucket.prs)}`);
  const figures = [facts.median !== null ? `median ${formatMinutes(facts.median)}` : "", facts.p90 !== null ? `90th percentile ${formatMinutes(facts.p90)}` : ""].filter(Boolean);
  return `Pull requests by time from opening to merge. ${parts.join(", ")}${figures.length ? `. ${figures.join(", ")}` : ""}.`;
}

/** What Checky reads of the panel (docs/adr/0301). */
export function reviewSummary(facts: ReviewFacts): string {
  const points = facts.points;
  const big = points.length > 0 ? [...points].sort((a, b) => b.lines - a.lines)[0]! : null;
  const most = points.length > 0 ? Math.max(...points.map((point) => point.comments)) : null;
  return joinClauses([
    `${counted(facts.prs, "merged pull request")} with a review record, ${formatInt(facts.thin)} thinly reviewed (${thinShare(facts)})`,
    facts.median !== null ? `median time to merge ${formatMinutes(facts.median)}` : "",
    facts.p90 !== null ? `90th percentile ${formatMinutes(facts.p90)}` : "",
    big ? `largest ${formatInt(big.lines)} changed lines with ${counted(big.comments, "review comment")}` : "",
    most !== null ? `most review comments on one pull request: ${formatInt(most)}` : "",
  ]);
}
