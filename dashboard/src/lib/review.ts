import "server-only";

import { execFile } from "node:child_process";

import { askEnvironment, checkyRoot, parseOutput } from "./ask";

// Runs "checky review" for one verdict on a derived decision. The command appends the verdict to the review
// log, runs the thinkers that read decisions again and writes the export, so the next render shows the result.
// It is started without a shell: every value is one argument and is never interpreted.

export const VERDICTS = ["confirmed", "corrected", "rejected", "withdrawn"] as const;
export type Verdict = (typeof VERDICTS)[number];

/** The thinkers behind a decision run again, some of them with a model. That takes longer than a question. */
export const REVIEW_TIMEOUT_SECONDS = 600;

export interface ReviewInput {
  adrId: string;
  verdict: Verdict;
  reviewer: string;
  comment: string;
  reason: string;
  alternatives: string;
}

/** Why the verdict was not applied, or null when it was. Never throws. */
export function runReview(repo: string, input: ReviewInput): Promise<string | null> {
  const args = ["run", "checky", "review", repo, input.adrId, "--verdict", input.verdict, "--reviewer", input.reviewer, "--json"];
  if (input.comment) args.push("--comment", input.comment);
  if (input.verdict === "corrected") {
    if (input.reason) args.push("--reason", input.reason);
    if (input.alternatives) args.push("--alternatives", input.alternatives);
  }
  return new Promise((resolve) => {
    execFile(
      /* turbopackIgnore: true */ "uv",
      args,
      { cwd: checkyRoot(), env: askEnvironment(), timeout: REVIEW_TIMEOUT_SECONDS * 1000, maxBuffer: 32 * 1024 * 1024, shell: false, windowsHide: true },
      (error, stdout, stderr) => {
        const data = parseOutput(String(stdout));
        const stated = data && typeof data.error === "string" && data.error.length > 0 ? data.error : null;
        if (!error) {
          resolve(data ? stated : "The command finished, but it did not print a JSON object.");
        } else if ((error as NodeJS.ErrnoException).code === "ENOENT") {
          resolve("The command \"uv\" was not found. A verdict needs the Checky command line on this machine.");
        } else if (error.killed) {
          resolve(`The command did not finish within ${REVIEW_TIMEOUT_SECONDS} seconds and was stopped. The verdict is in the review log and is applied by the next run.`);
        } else {
          resolve(stated ?? `The command failed. ${String(stderr).trim().slice(0, 400)}`.trim());
        }
      },
    );
  });
}
