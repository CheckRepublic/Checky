"use server";

import { randomBytes } from "node:crypto";

import { headers } from "next/headers";
import { redirect } from "next/navigation";

import { rememberResult, runAsk, type AskUsage } from "@/lib/ask";
import { cleanQuestion, questionProblem } from "@/lib/askLimits";
import { isBusy, limitAsk, MAX_ASKS_PER_REPO } from "@/lib/askThrottle";
import { authEnabled, recordOwner } from "@/lib/auth";
import { listRepos } from "@/lib/board";
import { parsePersona, withPersona } from "@/lib/persona";
import { clientIp, hit, over, wait } from "@/lib/rateLimit";
import { canAsk, currentViewer } from "@/lib/viewer";

export interface AskState {
  /** Why the last question got no answer. */
  error: string | null;
  /** The question as it was sent, so the field keeps it after an error. */
  text: string;
  /** Tokens the failed attempt used, when the command reported them. */
  usage: AskUsage | null;
}

// Limits of the public dashboard (docs/adr/0228). A login is one browser; anyone can make several
// logins, so the limits for all logins together bound the cost, and the spending limit of the gateway
// stops all paid calls at 90 % of its budget.
const PER_LOGIN_MS = 15_000;
const PER_ADDRESS = { limit: 8, windowMs: 60_000 };
const ALL_LOGINS = { limit: 12, windowMs: 60_000 };
const ALL_LOGINS_HOUR = { limit: 200, windowMs: 60 * 60_000 };

function waitFor(key: string, limit: number, windowMs: number): number {
  return Math.max(0, wait(key, limit, windowMs));
}

function seconds(ms: number): number {
  return Math.max(1, Math.ceil(ms / 1000));
}

/**
 * Runs the ask command for one question. On success the browser goes to the answer.
 * On failure the form gets the reason; the page keeps working as a reader of earlier answers.
 */
export async function askQuestion(repo: string, _previous: AskState, form: FormData): Promise<AskState> {
  const text = cleanQuestion(form.get("question"));
  const personaValue = form.get("persona");
  const persona = parsePersona(typeof personaValue === "string" ? personaValue : null);

  // The role is checked here, not only by hiding the form: an action can be called without the page.
  const viewer = await currentViewer();
  if (!viewer) return { error: "Your login has expired. Log in again.", text, usage: null };
  if (!canAsk(viewer.role)) return { error: "This login can read answers, but it cannot ask.", text, usage: null };
  const save = viewer.role === "admin" && form.get("save") === "1";

  const problem = questionProblem(text);
  if (problem) return { error: problem, text, usage: null };
  if (!(await listRepos()).some((entry) => entry.name === repo)) {
    return { error: "This repository is not in the export.", text, usage: null };
  }

  // A busy repository refuses before any limit is counted, so a refused question costs no one a slot.
  if (isBusy(repo)) return { error: `${MAX_ASKS_PER_REPO} questions are being answered for this repository. Try again in a minute.`, text, usage: null };

  if (authEnabled() && viewer.role !== "admin") {
    const ip = clientIp(await headers());
    const checks: Array<[string, number, number, string]> = [
      [`ask:login:${viewer.sub}`, 1, PER_LOGIN_MS, "You can ask one question every 15 seconds."],
      [`ask:ip:${ip}`, PER_ADDRESS.limit, PER_ADDRESS.windowMs, "Many questions came from your network just now."],
      ["ask:all", ALL_LOGINS.limit, ALL_LOGINS.windowMs, "Many people are asking right now."],
      ["ask:all:hour", ALL_LOGINS_HOUR.limit, ALL_LOGINS_HOUR.windowMs, "The question limit for this hour is reached."],
    ];
    // Check every limit first and count only when all of them admit the question.
    for (const [key, limit, windowMs, message] of checks) {
      if (over(key, limit, windowMs)) return { error: `${message} Try again in ${seconds(waitFor(key, limit, windowMs))} seconds.`, text, usage: null };
    }
    for (const [key, limit, windowMs] of checks) hit(key, limit, windowMs);
  }

  const result = await limitAsk(repo, () => runAsk(repo, text, persona, save, authEnabled() ? viewer.sub : ""));
  if (typeof result === "string") return { error: result, text, usage: null };
  // The question belongs to this login even when it got no answer, so the login sees it in its list.
  const owned = [result.question?.id, result.answer?.id].filter((id): id is string => Boolean(id));
  if (authEnabled() && owned.length > 0) recordOwner(viewer.sub, owned);
  if (result.error !== null || !result.answer) {
    return { error: publicError(viewer.role, result.error ?? "The command returned no answer."), text, usage: result.usage };
  }
  rememberResult(repo, result);
  redirect(withPersona(`/${repo}/ask?answer=${encodeURIComponent(result.answer.id)}`, persona));
}

/**
 * The text of a failed question for the browser. On the public dashboard only admins see the details:
 * they can name paths, commands or limits of the server. The details go to the server log.
 */
function publicError(role: string, detail: string): string {
  if (!authEnabled() || role === "admin") return detail;
  const ref = randomBytes(4).toString("hex");
  console.error(`[ask ${ref}] ${detail}`);
  return `The question could not be answered right now (reference ${ref}). Try again in a minute.`;
}
