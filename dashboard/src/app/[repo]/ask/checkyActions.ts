"use server";

import { randomBytes } from "node:crypto";

import { createElement, type ReactNode } from "react";

import { ViewRenderer } from "@/components/views/ViewRenderer";
import { answerTargets, type AnswerTarget } from "@/lib/answerTargets";
import { CHAT_TIMEOUT_SECONDS, cleanQuestion } from "@/lib/askLimits";
import { answerReply, loadAnswer, questionContext, runQuestion, typedOfBox, type BoxContext } from "@/lib/askRun";
import { listRepos } from "@/lib/board";
import { sorryLine } from "@/lib/checkyLines";
import { cleanRefs } from "@/lib/checkySources";
import { MAX_BOX_CONTEXT } from "@/lib/checkyPage";
import { isRecord, str } from "@/lib/payload";
import { PERSONAS, parsePersona, type Persona } from "@/lib/persona";
import { cleanHistory, quickAnswer } from "@/lib/quickAnswer";
import { currentViewer } from "@/lib/viewer";

// Checky's chat (docs/adr/0284). A question runs with the checks and limits of runQuestion; the reply
// carries the rendered answer view, which the board of his desk shows over the current page (0320). No
// redirect: the reader stays where he is, and ?answer=<id> on any page of the repository opens it again.
// When the full answer fails for a reason that is not the user's, he answers quickly from the page
// instead, and when that fails too he says so in a friendly line: the chat never shows a server failure
// as an error (docs/adr/0310).

/** A quick answer without the board (docs/adr/0310), or with `sorry` the line that no answer came. */
export interface QuickReply {
  ok: true;
  quick: true;
  /** No answer at all: `reply` is a character line of checkyLines, not model text. */
  sorry: boolean;
  question: string;
  title: string;
  reply: string;
  mentions: string[];
  view: null;
}

export type CheckyReply =
  | QuickReply
  | {
      ok: true;
      quick?: false;
      answerId: string;
      question: string;
      title: string;
      /** What Checky says in the chat: 1 to 3 sentences of the answer, else its title. */
      reply: string;
      /** Names of modules, findings and decisions the view shows. */
      mentions: string[];
      /** Pages of the dashboard the view names, for "Take me to" under the reply. */
      targets: AnswerTarget[];
      view: ReactNode;
    }
  | { ok: false; error: string };

/** A reply with an answer of the board, or why there is none: what openAnswer gives. */
export type BoardReply = Exclude<CheckyReply, QuickReply>;

/** The box a question is about, from the browser. Its text keeps its lines; questionContext cleans and cuts it. */
function boxOf(value: unknown): BoxContext | null {
  if (!isRecord(value)) return null;
  const title = cleanQuestion(value.title).slice(0, 120);
  if (!title) return null;
  const context = typeof value.context === "string" ? value.context.slice(0, MAX_BOX_CONTEXT * 2) : "";
  return { title, context, page: cleanQuestion(value.page).slice(0, 80), sources: cleanRefs(value.sources) };
}

async function reply(repo: string, answerId: string, persona: Persona, question: string | null): Promise<BoardReply> {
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
    targets: await answerTargets(repo, answer),
    // Rendered here: the client gets the finished view of the server components.
    view: createElement(ViewRenderer, {
      repo, spec: answer.payload, persona, extraNotes: recalled?.notes, replacedNotes: replaced, decisionBounds,
    }),
  };
}

/** The full answer failed on the server: the quick answer from the page, else the friendly line. */
async function quick(repo: string, question: string, persona: Persona, context: string, history: string, failed: { ref: string; detail: string }): Promise<QuickReply> {
  const base: Omit<QuickReply, "sorry" | "reply"> = { ok: true, quick: true, question, title: question, mentions: [], view: null };
  try {
    const answer = await quickAnswer(repo, { question, persona, context, history });
    if (answer) {
      console.error(`[chat ${failed.ref}] no full answer, Checky answered quickly from the page`);
      return { ...base, sorry: false, reply: answer };
    }
  } catch (error) {
    console.error(`[chat ${failed.ref}] the quick answer failed too: ${String(error)}`);
  }
  console.error(`[chat ${failed.ref}] no full and no quick answer, Checky says so`);
  return { ...base, sorry: true, reply: sorryLine(failed.detail) };
}

/**
 * Asks one question for Checky's chat. `page` is what the user sees on the page (lib/checkyPage.ts); it
 * goes to the command beside the question, with the box the question is about first (docs/adr/0300).
 * `history` is the last turns of the chat: the full answer gets them in its context, so a follow-up like
 * "and why?" knows what it refers to, and the quick answer as its own --history. The full answer gets
 * CHAT_TIMEOUT_SECONDS; when it fails for a reason that is not the user's, the quick answer stands in.
 */
export async function askChecky(
  repo: string,
  input: { question: string; persona: string; box?: BoxContext; page?: string; history?: string },
): Promise<CheckyReply> {
  const question = cleanQuestion(input?.question);
  const persona = parsePersona(typeof input?.persona === "string" ? input.persona : null);
  const box = boxOf(input?.box);
  // Cut before it is cleaned: a page of the browser is never longer than the limit, a forged one may be.
  const page = typeof input?.page === "string" ? input.page.slice(0, 8000) : "";
  const history = cleanHistory(input?.history);
  // The quick answer reads the chat from --history, so its context stays without it.
  const context = questionContext(page, box);
  try {
    const run = await runQuestion(repo, question, persona, { context: questionContext(page, box, history), timeoutSeconds: CHAT_TIMEOUT_SECONDS });
    // A refusal the user should read (login, role, the text, a limit) keeps its own text.
    if (!run.ok) {
      if (!run.failed) return { ok: false, error: run.error };
      return await quick(repo, question, persona, context, history, run.failed);
    }
    const full = await reply(repo, run.answer.id, persona, question);
    if (full.ok) return full;
    const ref = randomBytes(4).toString("hex");
    console.error(`[ask ${ref}] the answer ran but cannot be shown: ${full.error}`);
    return await quick(repo, question, persona, context, history, { ref, detail: full.error });
  } catch (error) {
    const ref = randomBytes(4).toString("hex");
    console.error(`[ask ${ref}] ${String(error)}`);
    return { ok: true, quick: true, sorry: true, question, title: question, reply: sorryLine(""), mentions: [], view: null };
  }
}

/**
 * Opens an answer that exists: a saved question, an entry of the history, a link with ?answer=<id>.
 * Reading needs a login, not the right to ask.
 */
export async function openAnswer(repo: string, answerId: string, persona: string): Promise<BoardReply> {
  if (!(await currentViewer())) return { ok: false, error: "Your login has expired. Log in again." };
  if (typeof answerId !== "string" || !answerId) return { ok: false, error: "I can't find this answer. It may belong to an older export." };
  if (!(await listRepos()).some((entry) => entry.name === repo)) return { ok: false, error: "This repository is not in the export." };
  return reply(repo, answerId, parsePersona(typeof persona === "string" ? persona : null), null);
}
