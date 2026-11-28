"use server";

import { redirect } from "next/navigation";

import type { AskUsage } from "@/lib/ask";
import { cleanQuestion } from "@/lib/askLimits";
import { runQuestion } from "@/lib/askRun";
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
 * The checks and the limits are those of runQuestion, which Checky's chat shares (docs/adr/0284).
 */
export async function askQuestion(repo: string, _previous: AskState, form: FormData): Promise<AskState> {
  const text = cleanQuestion(form.get("question"));
  const personaValue = form.get("persona");
  const persona = parsePersona(typeof personaValue === "string" ? personaValue : null);

  const run = await runQuestion(repo, text, persona, { save: form.get("save") === "1" });
  if (!run.ok) return { error: run.error, text, usage: run.usage };
  redirect(withPersona(`/${repo}/ask?answer=${encodeURIComponent(run.answer.id)}`, persona));
}
