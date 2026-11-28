"use server";

import { revalidatePath } from "next/cache";

import { listRepos } from "@/lib/board";
import { runReview, VERDICTS, type ReviewProgress, type Verdict } from "@/lib/review";
import { canReview, currentViewer } from "@/lib/viewer";

export interface ReviewState {
  /** Why the last verdict was not applied. */
  error: string | null;
  /** The verdict that was applied last, for the line under the form. */
  done: string | null;
  /** The verdict is recorded and is being applied: the page shows it by itself in a moment. */
  running?: boolean;
}

const MAX_TEXT = 2000;

function field(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value.trim().replace(/\s+/g, " ").slice(0, MAX_TEXT) : "";
}

/** Records one verdict on a derived decision and returns at once. The command applies it in the background. */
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

  // The command says "recorded" within a moment and goes on by itself: it makes the board show the verdict
  // and then runs what depends on decisions, which can take minutes. The action answers after "recorded",
  // so the reviewer is not kept waiting and can give the next verdict. Commands on one board wait for
  // each other, and each one has recorded its verdict before it waits.
  if (running(repo) >= MAX_REVIEWS_AT_ONCE) {
    return { error: "Several verdicts are still being applied for this repository. Try again in a minute.", done: null };
  }
  const first = await new Promise<ReviewProgress>((resolve) => {
    let answered = false;
    started(repo, 1);
    void runReview(repo, { adrId, verdict, reviewer, comment, reason, alternatives: "", ground }, (step) => {
      if (!answered) {
        answered = true;
        resolve(step);
      } else if (step.error) {
        // the reviewer has their answer already: what goes wrong later is for the log, and the card says it
        console.error(`[review ${repo} ${adrId}] ${step.phase}: ${step.error}`);
      }
    }).finally(() => started(repo, -1));
  });
  if (first.error) return { error: first.error, done: null };
  revalidatePath(`/${repo}`, "layout");
  return { error: null, done: verdict, running: true };
}

// Review commands this server started and that have not ended, per repository.
const COUNT_KEY = Symbol.for("checky.review.running");
const MAX_REVIEWS_AT_ONCE = 6;

function counts(): Map<string, number> {
  const holder = globalThis as unknown as Record<symbol, Map<string, number> | undefined>;
  return (holder[COUNT_KEY] ??= new Map());
}

function running(repo: string): number {
  return counts().get(repo) ?? 0;
}

function started(repo: string, by: number): void {
  counts().set(repo, Math.max(0, running(repo) + by));
}
