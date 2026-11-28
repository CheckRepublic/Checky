"use server";

import { redirect } from "next/navigation";

import { rememberResult, runAsk, type AskUsage } from "@/lib/ask";
import { cleanQuestion, questionProblem } from "@/lib/askLimits";
import { limitAsk } from "@/lib/askThrottle";
import { listRepos } from "@/lib/board";
import { parsePersona, withPersona } from "@/lib/persona";

export interface AskState {
  /** Why the last question got no answer. */
  error: string | null;
  /** The question as it was sent, so the field keeps it after an error. */
  text: string;
  /** Tokens the failed attempt used, when the command reported them. */
  usage: AskUsage | null;
}

/**
 * Runs the ask command for one question. On success the browser goes to the answer.
 * On failure the form gets the reason; the page keeps working as a reader of earlier answers.
 */
export async function askQuestion(repo: string, _previous: AskState, form: FormData): Promise<AskState> {
  const text = cleanQuestion(form.get("question"));
  const personaValue = form.get("persona");
  const persona = parsePersona(typeof personaValue === "string" ? personaValue : null);

  const problem = questionProblem(text);
  if (problem) return { error: problem, text, usage: null };
  if (!(await listRepos()).some((entry) => entry.name === repo)) {
    return { error: "This repository is not in the export.", text, usage: null };
  }

  const result = await limitAsk(repo, () => runAsk(repo, text, persona));
  if (typeof result === "string") return { error: result, text, usage: null };
  if (result.error !== null || !result.answer) {
    return { error: result.error ?? "The command returned no answer.", text, usage: result.usage };
  }
  rememberResult(repo, result);
  redirect(withPersona(`/${repo}/ask?answer=${encodeURIComponent(result.answer.id)}`, persona));
}
