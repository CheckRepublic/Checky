// Everything the export holds about one merged pull request, for the page of "Look first" (docs/adr/0330):
// its size, its review, its checks, where its lines landed, what its description says, and the decisions that
// were read out of it. The export holds a part of the notes only, so every field can be missing.

import { getNotes } from "./board";
import { loadDecisions } from "./decisions";
import { num, rec, str } from "./payload";
import type { Note } from "./types";

export interface ChangeDetail {
  number: number;
  /** The notes about this change, for the sources of Checky's explanation and for the links. */
  notes: { change: string | null; review: string | null; pull: string | null };
  /** What the description of the pull request says, without its title. "" when the export has none. */
  description: string;
  additions: number | null;
  deletions: number | null;
  approvals: number | null;
  reviewComments: number | null;
  conversationComments: number | null;
  minutesToMerge: number | null;
  /** The author merged it. null: not known. */
  selfMerge: boolean | null;
  checks: { runs: number; failed: number } | null;
  /** Added lines per module, the largest first. */
  modules: [string, number][];
  /** Added lines per file, the largest first. */
  files: [string, number][];
  mergeCommit: string;
  mergedAt: string;
  /** The decisions that name this pull request as a source. */
  decisions: { id: string; title: string; decision: string; reason: string }[];
}

const numberOf = (note: Note): number | null => num(note.payload.pr_number) ?? num(note.payload.number);

function counts(value: unknown): [string, number][] {
  return Object.entries(rec(value))
    .filter((entry): entry is [string, number] => typeof entry[1] === "number" && entry[1] > 0)
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}

/** The description of a change without the title in front and without markdown marks. */
function describe(intent: string, title: string): string {
  const plain = intent.replace(/`/g, "").replace(/\s+/g, " ").trim();
  const head = title.replace(/`/g, "").trim();
  const rest = head && plain.startsWith(head) ? plain.slice(head.length).replace(/^[.:\s]+/, "") : plain;
  return rest.replace(/^Summary:\s*/i, "");
}

/** null: the export holds no note about this pull request. */
export async function changeDetail(repo: string, number: number): Promise<ChangeDetail | null> {
  const [changes, reviews, github, pulls, { decisions }] = await Promise.all([
    getNotes(repo, "change"),
    getNotes(repo, "change.review"),
    getNotes(repo, "github.review"),
    getNotes(repo, "github.pull_request"),
    loadDecisions(repo),
  ]);
  const of = (notes: readonly Note[]) => notes.find((note) => numberOf(note) === number) ?? null;
  const change = of(changes);
  const review = of(reviews);
  const hub = of(github);
  const pull = of(pulls);
  if (!change && !review && !hub && !pull) return null;
  const ci = change ? rec(change.payload.ci) : {};
  const from = decisions.filter((decision) => decision.restates === null && decision.sources.some((note) => numberOf(note) === number));
  return {
    number,
    notes: { change: change?.id ?? null, review: review?.id ?? null, pull: pull?.id ?? null },
    description: change ? describe(str(change.payload.intent), str(change.payload.title)) : "",
    additions: hub ? num(hub.payload.additions) : null,
    deletions: hub ? num(hub.payload.deletions) : null,
    approvals: (review ? num(review.payload.approvals) : null) ?? (hub ? num(hub.payload.approvals) : null),
    reviewComments: (review ? num(review.payload.review_comments) : null) ?? (hub ? num(hub.payload.review_comments) : null),
    conversationComments: (review ? num(review.payload.conversation_comments) : null) ?? (hub ? num(hub.payload.comments) : null),
    minutesToMerge: review ? num(review.payload.minutes_to_merge) : null,
    selfMerge: review && typeof review.payload.self_merge === "boolean" ? review.payload.self_merge : null,
    checks: num(ci.runs) !== null ? { runs: num(ci.runs) ?? 0, failed: num(ci.failed) ?? 0 } : null,
    modules: review ? counts(review.payload.module_added) : [],
    files: review ? counts(review.payload.file_added) : [],
    mergeCommit: str(pull?.payload.merge_commit_sha) || str((change?.payload.commits as unknown[] | undefined)?.[0]),
    mergedAt: str(change?.payload.merged_at) || str(pull?.payload.merged_at),
    decisions: from.map((decision) => ({ id: decision.note.id, title: decision.title, decision: decision.decision, reason: decision.reason })),
  };
}

/** "40 hours", "3 days", "25 minutes": the time from opening to the merge. */
export function openFor(minutes: number): string {
  if (minutes < 90) return `${Math.round(minutes)} minutes`;
  const hours = minutes / 60;
  if (hours < 48) return `${Math.round(hours)} hours`;
  return `${Math.round(hours / 24)} days`;
}
