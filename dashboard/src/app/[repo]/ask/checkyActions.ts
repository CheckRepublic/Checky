"use server";

import { createElement, type ReactNode } from "react";

import { ViewRenderer } from "@/components/views/ViewRenderer";
import { cleanQuestion } from "@/lib/askLimits";
import { answerReply, loadAnswer, questionContext, runQuestion, typedOfBox, type BoxContext } from "@/lib/askRun";
import { listRepos } from "@/lib/board";
import { MAX_BOX_CONTEXT } from "@/lib/checkyPage";
import { isRecord, str } from "@/lib/payload";
import { PERSONAS, parsePersona, withPersona, type Persona } from "@/lib/persona";
import { currentViewer } from "@/lib/viewer";

// Checky's chat (docs/adr/0284). A question runs with the checks and limits of the Ask page; the reply
// carries the rendered answer view, which his board shows over the current page. No redirect: the
// reader stays where he is, and the Ask page keeps the answer at its address.

export type CheckyReply =
  | {
      ok: true;
      answerId: string;
      question: string;
      title: string;
      /** What Checky says in the chat: 1 to 3 sentences of the answer, else its title. */
      reply: string;
      /** Names of modules, findings and decisions the view shows. */
      mentions: string[];
      /** The answer on the Ask page. */
      href: string;
      view: ReactNode;
    }
  | { ok: false; error: string };

/** The box a question is about, from the browser. Its text keeps its lines; questionContext cleans and cuts it. */
function boxOf(value: unknown): BoxContext | null {
  if (!isRecord(value)) return null;
  const title = cleanQuestion(value.title).slice(0, 120);
  if (!title) return null;
  const context = typeof value.context === "string" ? value.context.slice(0, MAX_BOX_CONTEXT * 2) : "";
  return { title, context, page: cleanQuestion(value.page).slice(0, 80) };
}

async function reply(repo: string, answerId: string, persona: Persona, question: string | null): Promise<CheckyReply> {
  const loaded = await loadAnswer(repo, answerId, await currentViewer());
  const { answer, recalled, replaced, decisionBounds } = loaded;
  if (!answer) return { ok: false, error: "I can't find this answer. It may belong to an older export." };
  if (str(answer.payload.error)) return { ok: false, error: "This question has no answer yet. The last try failed." };
  const { title: written, reply: line, mentions } = await answerReply(repo, answer, recalled?.notes);
  const implicit = PERSONAS.find((entry) => entry.id === str(answer.payload.persona))?.question;
  // An older question about a box went out with the box around it. A title that repeats that text would
  // put the box context on the board: the typed question stands in for it.
  const sent = loaded.questionText;
  const typed = sent ? typedOfBox(sent) : null;
  const title = sent && typed && written.includes(sent) ? written.replace(sent, typed) : written;
  return {
    ok: true,
    answerId: answer.id,
    question: question ?? typed ?? sent ?? implicit ?? title,
    title,
    reply: line,
    mentions,
    href: withPersona(`/${repo}/ask?answer=${encodeURIComponent(answer.id)}`, persona),
    // Rendered here, as on the Ask page: the client gets the finished view of the server components.
    view: createElement(ViewRenderer, {
      repo, spec: answer.payload, persona, extraNotes: recalled?.notes, replacedNotes: replaced, decisionBounds,
    }),
  };
}

/**
 * Asks one question for Checky's chat. `page` is what the user sees on the page (lib/checkyPage.ts); it
 * goes to the command beside the question, with the box the question is about first (docs/adr/0300).
 */
export async function askChecky(
  repo: string,
  input: { question: string; persona: string; box?: BoxContext; page?: string },
): Promise<CheckyReply> {
  const question = cleanQuestion(input?.question);
  const persona = parsePersona(typeof input?.persona === "string" ? input.persona : null);
  const box = boxOf(input?.box);
  // Cut before it is cleaned: a page of the browser is never longer than the limit, a forged one may be.
  const page = typeof input?.page === "string" ? input.page.slice(0, 8000) : "";
  const run = await runQuestion(repo, question, persona, { context: questionContext(page, box) });
  if (!run.ok) return { ok: false, error: run.error };
  return reply(repo, run.answer.id, persona, question);
}

/** Opens an answer that exists, for example the one of a saved question. Reading needs a login, not the right to ask. */
export async function openAnswer(repo: string, answerId: string, persona: string): Promise<CheckyReply> {
  if (!(await currentViewer())) return { ok: false, error: "Your login has expired. Log in again." };
  if (typeof answerId !== "string" || !answerId) return { ok: false, error: "I can't find this answer. It may belong to an older export." };
  if (!(await listRepos()).some((entry) => entry.name === repo)) return { ok: false, error: "This repository is not in the export." };
  return reply(repo, answerId, parsePersona(typeof persona === "string" ? persona : null), null);
}
