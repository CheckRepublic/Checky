"use server";

import { getManifest, listRepos } from "@/lib/board";
import { BACKUP_ID, roundRunning, runningElsewhere, startRound, type BoardCommand } from "@/lib/runNow";
import { canReview, currentViewer } from "@/lib/viewer";

export interface RunNowState {
  /** Why the round did not start. */
  error: string | null;
  /** The round was started and runs in the background. */
  started: boolean;
}

/** Starts one round: fetch the sources and run what has new input. Returns at once. */
export async function runNow(repo: string): Promise<RunNowState> {
  return start(repo, { name: "round" });
}

/** Sets the board aside and builds it again from nothing. Returns at once. */
export async function rebuildBoard(repo: string): Promise<RunNowState> {
  return start(repo, { name: "rebuild" });
}

/** Puts a board that was set aside back in place. Returns at once. */
export async function restoreBoard(repo: string, backup: string): Promise<RunNowState> {
  // only a backup the export lists: the id becomes an argument of a command
  if (!BACKUP_ID.test(backup) || !(await getManifest(repo))?.backups.some((item) => item.id === backup)) return { error: "This backup is not in the export.", started: false };
  return start(repo, { name: "restore", backup });
}

/** Moves the demo one commit forward on its upstream and runs one round. Returns at once. */
export async function demoStep(repo: string): Promise<RunNowState> {
  return start(repo, { name: "demo-step" });
}

/** Puts the demo back some commits behind its upstream and runs one round. Returns at once. */
export async function demoReset(repo: string): Promise<RunNowState> {
  return start(repo, { name: "demo-reset" });
}

async function start(repo: string, command: BoardCommand): Promise<RunNowState> {
  // The role is checked here, not only by hiding the button: an action can be called without the page.
  const viewer = await currentViewer();
  if (!viewer) return { error: "Your login has expired. Log in again.", started: false };
  if (!canReview(viewer.role)) return { error: "This login can watch a round, but it cannot start one.", started: false };
  if (!(await listRepos()).some((entry) => entry.name === repo)) return { error: "This repository is not in the export.", started: false };
  if (roundRunning(repo)) return command.name === "round" ? { error: null, started: true } : { error: "A round of this repository is under way. Wait until it has ended.", started: false };
  const elsewhere = runningElsewhere(repo);
  if (elsewhere) return { error: `Another command (${elsewhere}) works on this repository on the server right now. Wait until it has ended.`, started: false };
  const problem = startRound(repo, command);
  return { error: problem, started: problem === null };
}
