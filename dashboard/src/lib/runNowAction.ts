"use server";

import { listRepos } from "@/lib/board";
import { roundRunning, startRound } from "@/lib/runNow";
import { canReview, currentViewer } from "@/lib/viewer";

export interface RunNowState {
  /** Why the round did not start. */
  error: string | null;
  /** The round was started and runs in the background. */
  started: boolean;
}

/** Starts one round: fetch the sources and run what has new input. Returns at once. */
export async function runNow(repo: string): Promise<RunNowState> {
  // The role is checked here, not only by hiding the button: an action can be called without the page.
  const viewer = await currentViewer();
  if (!viewer) return { error: "Your login has expired. Log in again.", started: false };
  if (!canReview(viewer.role)) return { error: "This login can watch a round, but it cannot start one.", started: false };
  if (!(await listRepos()).some((entry) => entry.name === repo)) return { error: "This repository is not in the export.", started: false };
  if (roundRunning(repo)) return { error: null, started: true };
  const problem = startRound(repo);
  return { error: problem, started: problem === null };
}
