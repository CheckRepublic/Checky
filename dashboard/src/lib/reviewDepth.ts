import { isRecord, num, rec, recList, str, type Dict } from "./payload";

// The review block of a cohort.report note (docs/adr/0282), read defensively: exports made before it
// have no such block, and a quarter without pull requests has null ratios.

export interface ReviewQuarter {
  /** "2026-Q4", as cohort.ai writes it. */
  quarter: string;
  from: string;
  to: string;
  /** The history window cuts the quarter, at its start or at the later snapshot. */
  partial: boolean;
  changes: number | null;
  withRecord: number | null;
  botPullRequests: number | null;
  /** Pull requests opened by people with a review record. Bots are left out of every rate. */
  merged: number | null;
  changedLines: number | null;
  reviewComments: number | null;
  commentsPer100: number | null;
  medianMinutesToMerge: number | null;
  shareThin: number | null;
  shareSelfMerged: number | null;
  shareWithoutApproval: number | null;
}

export interface ReviewRule {
  minLines: number | null;
  maxApprovals: number | null;
  maxCommentsPer100: number | null;
}

export interface ReviewCoverage {
  changes: number | null;
  pullRequestChanges: number | null;
  withRecord: number | null;
  botPullRequests: number | null;
  base: number | null;
  shareWithRecord: number | null;
}

export interface ReviewBlock {
  rule: ReviewRule;
  coverage: ReviewCoverage;
  quarters: ReviewQuarter[];
}

/** The review block of a cohort report payload, or null when the export has none. */
export function readReview(payload: Dict): ReviewBlock | null {
  const review = payload.review;
  if (!isRecord(review)) return null;
  const rule = rec(review.rule);
  const coverage = rec(review.coverage);
  const quarters = recList(review.quarters).map(
    (quarter): ReviewQuarter => ({
      quarter: str(quarter.quarter),
      from: str(quarter.from),
      to: str(quarter.to),
      partial: quarter.partial === true,
      changes: num(quarter.changes),
      withRecord: num(quarter.with_record),
      botPullRequests: num(quarter.bot_pull_requests),
      merged: num(quarter.merged_pull_requests),
      changedLines: num(quarter.changed_lines),
      reviewComments: num(quarter.review_comments),
      commentsPer100: num(quarter.review_comments_per_100_lines),
      medianMinutesToMerge: num(quarter.median_minutes_to_merge),
      shareThin: num(quarter.share_thin),
      shareSelfMerged: num(quarter.share_self_merged),
      shareWithoutApproval: num(quarter.share_without_approval),
    }),
  );
  return {
    rule: { minLines: num(rule.min_lines), maxApprovals: num(rule.max_approvals), maxCommentsPer100: num(rule.max_comments_per_100_lines) },
    coverage: {
      changes: num(coverage.changes),
      pullRequestChanges: num(coverage.pull_request_changes),
      withRecord: num(coverage.with_record),
      botPullRequests: num(coverage.bot_pull_requests),
      base: num(coverage.base),
      shareWithRecord: num(coverage.share_with_record),
    },
    quarters,
  };
}

/** 296 minutes -> "4.9 h", 4000 minutes -> "2.8 d". */
export function formatMinutes(minutes: number): string {
  if (minutes < 60) return `${Math.round(minutes).toLocaleString("en-US")} min`;
  const hours = minutes / 60;
  return hours < 48 ? `${hours.toFixed(1)} h` : `${(hours / 24).toFixed(1)} d`;
}

/** "2026-Q4" -> "Q4 2026". Anything else is returned as it is. */
export function formatQuarter(quarter: string): string {
  const match = /^(\d{4})-Q([1-4])$/.exec(quarter);
  return match ? `Q${match[2]} ${match[1]}` : quarter;
}

/** The year of "2026-Q4", or null. */
export function quarterYear(quarter: string): number | null {
  const match = /^(\d{4})-Q[1-4]$/.exec(quarter);
  return match ? Number(match[1]) : null;
}

/**
 * The two quarters the headline compares: the first and the last full quarter that had pull requests with
 * a rate. A partial quarter is left out at both ends, since a cut quarter holds fewer pull requests by
 * construction and would read as a fall.
 */
export function comparedQuarters(quarters: readonly ReviewQuarter[]): { first: ReviewQuarter; last: ReviewQuarter } | null {
  const usable = quarters.filter((quarter) => !quarter.partial && quarter.merged !== null && quarter.merged > 0 && quarter.commentsPer100 !== null);
  const first = usable[0];
  const last = usable.at(-1);
  return first && last && first !== last ? { first, last } : null;
}

/** Below this relative change in either direction a measure counts as level. */
const LEVEL = 0.05;

/** "rose by 65%", "fell by 59%", "stayed about level". Integers keep their value when there is no base. */
export function movement(before: number, after: number, unit: (value: number) => string): string {
  if (before === 0) return after === 0 ? "stayed at zero" : `rose from zero to ${unit(after)}`;
  const relative = (after - before) / Math.abs(before);
  if (Math.abs(relative) < LEVEL) return "stayed about level";
  return `${relative > 0 ? "rose" : "fell"} by ${Math.round(Math.abs(relative) * 100)}%`;
}
