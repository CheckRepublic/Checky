import { askedQuestions, recentResults } from "@/lib/ask";
import { listRepos } from "@/lib/board";
import type { QuestionEntry, QuestionList } from "@/lib/checkyTypes";
import { formatDateTime } from "@/lib/format";
import { str } from "@/lib/payload";
import { PERSONAS, personaLabel } from "@/lib/persona";
import type { Note } from "@/lib/types";
import { currentViewer, questionVisible } from "@/lib/viewer";

// The history in Checky's desk (docs/adr/0315): the saved questions and the viewer's own, each with its
// current answer. It replaces the lists of the Ask page and reads them the same way: askedQuestions (the
// export, already cut to what this login may see) and the answers this server process gave and has not
// exported yet (recentResults, shown to the login that asked, as loadAnswer does). A route, not a server
// action: the browser runs server actions one after the other, so the list would wait behind a question.

/** The time of a question for the list. A question from the repo file has the fixed start date, which says nothing here. */
function when(value: string): string {
  return Date.parse(value) === 0 ? "" : formatDateTime(value);
}

function status(answer: Note | null): Pick<QuestionEntry, "answerId" | "title" | "failed"> {
  if (!answer) return { answerId: null, title: "", failed: false };
  const failed = str(answer.payload.error) !== "";
  return { answerId: failed ? null : answer.id, title: failed ? "" : str(answer.payload.title, answer.summary), failed };
}

export async function GET(_request: Request, context: RouteContext<"/api/[repo]/questions">) {
  // The proxy lets no request without a login through; the route checks it again (docs/adr/0228).
  const viewer = await currentViewer();
  if (!viewer) return Response.json({ ok: false, error: "Your login has expired. Log in again." } satisfies QuestionList, { status: 401 });
  const { repo } = await context.params;
  if (!(await listRepos()).some((entry) => entry.name === repo)) {
    return Response.json({ ok: false, error: "This repository is not in the export." } satisfies QuestionList, { status: 404 });
  }

  const exported = await askedQuestions(repo);
  const entries: QuestionEntry[] = exported.map((question) => ({
    id: question.note.id,
    text: question.text ?? PERSONAS.find((persona) => persona.id === question.persona)?.question ?? "Implicit question",
    persona: personaLabel(question.persona),
    implicit: question.text === null,
    saved: question.saved,
    fromRepoFile: question.saved && Date.parse(question.askedAt) === 0,
    askedAt: question.askedAt,
    when: when(question.askedAt),
    ...status(question.answer),
  }));

  // Answers of this server process that the export does not hold yet.
  const known = new Set(entries.map((entry) => entry.id));
  const fresh: QuestionEntry[] = [];
  for (const result of recentResults(repo)) {
    const { question, answer } = result;
    if (!question || !answer || known.has(question.id) || !questionVisible(viewer, answer.id, false)) continue;
    known.add(question.id);
    const askedAt = str(question.payload.as_of) || question.valid_from;
    fresh.push({
      id: question.id,
      text: typeof question.payload.text === "string" && question.payload.text ? question.payload.text : (PERSONAS.find((persona) => persona.id === str(question.payload.persona))?.question ?? "Implicit question"),
      persona: personaLabel(str(question.payload.persona)),
      implicit: typeof question.payload.text !== "string" || question.payload.text === "",
      saved: question.payload.saved === true,
      fromRepoFile: false,
      askedAt,
      when: when(askedAt),
      ...status(answer),
    });
  }

  const all = [...fresh, ...entries];
  const newest = (a: QuestionEntry, b: QuestionEntry) => b.askedAt.localeCompare(a.askedAt) || a.id.localeCompare(b.id);
  const list: QuestionList = { ok: true, saved: all.filter((entry) => entry.saved).sort(newest), asked: all.filter((entry) => !entry.saved).sort(newest) };
  return Response.json(list, { headers: { "cache-control": "no-store" } });
}
