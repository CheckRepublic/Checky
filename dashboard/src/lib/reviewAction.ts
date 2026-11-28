"use server";

import { revalidatePath } from "next/cache";

import { limitAsk } from "@/lib/askThrottle";
import { listRepos } from "@/lib/board";
import { runReview, VERDICTS, type Verdict } from "@/lib/review";

export interface ReviewState {
  /** Why the last verdict was not applied. */
  error: string | null;
  /** The verdict that was applied last, for the line under the form. */
  done: string | null;
}

const MAX_TEXT = 2000;

function field(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value.trim().replace(/\s+/g, " ").slice(0, MAX_TEXT) : "";
}

/** Records one verdict on a derived decision and applies it. The page shows the result when this returns. */
export async function reviewDecision(repo: string, adrId: string, _previous: ReviewState, form: FormData): Promise<ReviewState> {
  const verdict = field(form, "verdict") as Verdict;
  const reviewer = field(form, "reviewer");
  const reason = field(form, "reason");
  const alternatives = field(form, "alternatives");
  if (!VERDICTS.includes(verdict)) return { error: "Unknown verdict.", done: null };
  if (!reviewer) return { error: "Enter your name. A verdict without a name tells a reader nothing.", done: null };
  if (verdict === "corrected" && !reason && !alternatives) {
    return { error: "A correction needs the reason or the alternatives in your words.", done: null };
  }
  if (!/^derived-[A-Za-z0-9._-]+$/.test(adrId)) return { error: "Only a derived decision can be reviewed.", done: null };
  if (!(await listRepos()).some((entry) => entry.name === repo)) return { error: "This repository is not in the export.", done: null };

  const result = await limitAsk(repo, () => runReview(repo, { adrId, verdict, reviewer, comment: field(form, "comment"), reason, alternatives }));
  if (result !== null) return { error: result, done: null };
  revalidatePath(`/${repo}`, "layout");
  return { error: null, done: verdict };
}
