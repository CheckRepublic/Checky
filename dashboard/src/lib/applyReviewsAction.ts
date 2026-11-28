"use server";

import { revalidatePath } from "next/cache";

import { applyingReviews, startApplyReviews } from "@/lib/applyReviews";
import { listRepos } from "@/lib/board";
import { canReview, currentViewer } from "@/lib/viewer";

export interface ApplyReviewsState {
  /** Why the step did not start. */
  error: string | null;
  /** The step was started and runs in the background. */
  started: boolean;
}

/** Lets the analysis follow the verdicts that wait. Returns at once: the command runs in the background. */
export async function applyReviews(repo: string): Promise<ApplyReviewsState> {
  // The role is checked here, not only by hiding the button: an action can be called without the page.
  const viewer = await currentViewer();
  if (!viewer) return { error: "Your login has expired. Log in again.", started: false };
  if (!canReview(viewer.role)) return { error: "This login can read decisions, but it cannot start this.", started: false };
  if (!(await listRepos()).some((entry) => entry.name === repo)) return { error: "This repository is not in the export.", started: false };
  if (applyingReviews(repo)) return { error: null, started: true };
  const problem = startApplyReviews(repo);
  if (problem) return { error: problem, started: false };
  revalidatePath(`/${repo}`, "layout");
  return { error: null, started: true };
}
