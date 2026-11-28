"use server";

import { revalidatePath } from "next/cache";

import { ASK_TIMEOUT_SECONDS } from "@/lib/askLimits";
import { isBusy, limitAsk } from "@/lib/askThrottle";
import { listRepos } from "@/lib/board";
import { runReview, VERDICTS, type Verdict } from "@/lib/review";
import { canReview, currentViewer } from "@/lib/viewer";

export interface ReviewState {
  /** Why the last verdict was not applied. */
  error: string | null;
  /** The verdict that was applied last, for the line under the form. */
  done: string | null;
  /** The command is still running: the verdict shows after a reload. */
  running?: boolean;
}

const STILL_RUNNING = Symbol("still running");

const MAX_TEXT = 2000;

function field(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value.trim().replace(/\s+/g, " ").slice(0, MAX_TEXT) : "";
}

/** Records one verdict on a derived decision and applies it. The page shows the result when this returns. */
export async function reviewDecision(repo: string, adrId: string, _previous: ReviewState, form: FormData): Promise<ReviewState> {
  // The role is checked here, not only by hiding the form: an action can be called without the page.
  const viewer = await currentViewer();
  if (!viewer) return { error: "Your login has expired. Log in again.", done: null };
  if (!canReview(viewer.role)) return { error: "This login can read decisions, but it cannot review them.", done: null };

  // The form has one note. With Confirm it is the reason in the words of the reviewer, which makes the
  // verdict a correction. With any other verdict it is the comment.
  // "not_architecture" is a rejection that says why: the choice is a feature or product decision
  const button = field(form, "verdict");
  const ground = button === "not_architecture" ? button : "";
  const pressed = (ground ? "rejected" : button) as Verdict;
  const reviewer = field(form, "reviewer");
  const note = field(form, "note");
  if (!VERDICTS.includes(pressed) || pressed === "corrected") return { error: "Unknown verdict.", done: null };
  if (!reviewer) return { error: "Enter your name. A verdict without a name tells a reader nothing.", done: null };
  const verdict: Verdict = pressed === "confirmed" && note ? "corrected" : pressed;
  const reason = verdict === "corrected" ? note : "";
  const comment = verdict === "corrected" ? "" : note;
  if (!/^derived-[A-Za-z0-9._-]+$/.test(adrId)) return { error: "Only a derived decision can be reviewed.", done: null };
  if (!(await listRepos()).some((entry) => entry.name === repo)) return { error: "This repository is not in the export.", done: null };

  if (isBusy(repo)) return { error: "Another command is running for this repository. Try again in a minute.", done: null };
  // The command may run for minutes, and a proxy in front of the dashboard cuts a request long before that.
  // So the action answers in time and lets the command finish. The repository stays busy until it has.
  const command = limitAsk(repo, () => runReview(repo, { adrId, verdict, reviewer, comment, reason, alternatives: "", ground }));
  let timer: ReturnType<typeof setTimeout> | undefined;
  const waited = new Promise<typeof STILL_RUNNING>((resolve) => {
    timer = setTimeout(() => resolve(STILL_RUNNING), ASK_TIMEOUT_SECONDS * 1000);
  });
  const result = await Promise.race([command, waited]);
  clearTimeout(timer);
  if (result === STILL_RUNNING) {
    command.then((late) => {
      if (late !== null) console.error(`[review ${repo} ${adrId}] ${late}`);
    });
    return { error: null, done: verdict, running: true };
  }
  if (result !== null) return { error: result, done: null };
  revalidatePath(`/${repo}`, "layout");
  return { error: null, done: verdict };
}
