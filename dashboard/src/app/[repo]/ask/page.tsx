import type { Metadata } from "next";
import { Suspense } from "react";

import { AppLink } from "@/components/AppLink";
import { EmptyState } from "@/components/EmptyState";
import { InfoTip } from "@/components/InfoTip";
import { Mascot } from "@/components/Mascot";
import { ModelTag } from "@/components/ModelText";
import { NoteLink } from "@/components/NoteLink";
import { PageGrid } from "@/components/PageGrid";
import { Panel } from "@/components/Panel";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import { ViewRenderer } from "@/components/views/ViewRenderer";
import { askedQuestions, recallResult, type AskedQuestion } from "@/lib/ask";
import { getManifest, getNote, getNotesById } from "@/lib/board";
import { formatCost, formatDateTime, formatInt } from "@/lib/format";
import { rec, recList, str, strList } from "@/lib/payload";
import { PERSONAS, parsePersona, personaInfo } from "@/lib/persona";
import type { Note } from "@/lib/types";
import { cn } from "@/lib/utils";
import { canAsk, currentViewer, questionVisible } from "@/lib/viewer";

import { AskForm } from "./AskForm";

export const metadata: Metadata = { title: "Ask" };

const single = (value: string | string[] | undefined) => (Array.isArray(value) ? value[0] : value);

/** The time of a note for a list. A question from the repo file has the fixed start date, which says nothing here. */
function when(value: string): string {
  return Date.parse(value) === 0 ? "" : formatDateTime(value);
}

function personaLabel(id: string): string {
  return PERSONAS.find((persona) => persona.id === id)?.label ?? (id || "unknown");
}

/** IDs explicitly cited by an answer, including literal query filters. */
function citedIds(blocks: unknown): string[] {
  return recList(blocks).flatMap((block) => {
    switch (block.component) {
      case "FindingList":
      case "AdrTimeline":
      case "Text":
        return strList(block.notes);
      case "CodeExcerpt":
      case "MascotCallout":
        return typeof block.note === "string" ? [block.note] : [];
      case "Table":
      case "Chart":
      case "Graph":
      case "Timeline": {
        const id = rec(rec(block.query).where).id;
        return typeof id === "string" ? [id] : [];
      }
      case "Stack":
        return citedIds(block.blocks);
      case "Tabs":
        return recList(block.tabs).flatMap((tab) => citedIds(tab.blocks));
      default:
        return [];
    }
  });
}

function QuestionList({ repo, questions, active }: { repo: string; questions: readonly AskedQuestion[]; active: string | undefined }) {
  return (
    <ul className="m-0 flex list-none flex-col p-0">
      {questions.map((question) => {
        const implicit = PERSONAS.find((persona) => persona.id === question.persona)?.question;
        const answerHref = question.answer ? `/${repo}/ask?answer=${encodeURIComponent(question.answer.id)}` : null;
        const isActive = question.answer !== null && question.answer.id === active;
        const label = question.text ?? implicit ?? "Implicit question";
        const failed = question.answer !== null && str(question.answer.payload.error) !== "";
        const asked = when(question.askedAt);
        return (
          <li
            key={question.note.id}
            aria-current={isActive ? "true" : undefined}
            className={cn(
              "flex flex-col gap-1 border-b border-border px-5 py-3 shadow-[inset_3px_0_0_transparent] last:border-0",
              isActive && "bg-accent shadow-[inset_3px_0_0_var(--primary)]",
            )}
          >
            {answerHref ? (
              <AppLink href={answerHref} className="text-sm leading-snug font-medium [overflow-wrap:anywhere] hover:underline" scroll>
                {label}
              </AppLink>
            ) : (
              <span className="text-sm leading-snug font-medium [overflow-wrap:anywhere]">{label}</span>
            )}
            <div className="flex flex-wrap items-baseline gap-x-1.5 gap-y-0.5 text-xs text-muted-foreground">
              <span>{personaLabel(question.persona)}</span>
              {question.text === null ? <span title="The question a persona asks without typing it">· implicit</span> : null}
              {question.saved && Date.parse(question.askedAt) === 0 ? <span>· from the repo file</span> : null}
              {asked ? <span className="tabular-nums">· {asked}</span> : null}
              <span>
                ·{" "}
                {failed ? "the last try failed" : question.answer ? str(question.answer.payload.title, question.answer.summary) : "no answer in the export"}
              </span>
              <NoteLink repo={repo} id={question.note.id} className="ml-auto text-[11px] text-faint no-underline hover:text-primary" title="Open the question note" />
            </div>
          </li>
        );
      })}
    </ul>
  );
}

export default async function AskPage(props: PageProps<"/[repo]/ask">) {
  const [{ repo }, searchParams] = await Promise.all([props.params, props.searchParams]);
  const persona = parsePersona(searchParams.persona);
  const answerId = single(searchParams.answer);
  const [manifest, questions] = await Promise.all([getManifest(repo), askedQuestions(repo)]);
  const name = manifest?.display_name ?? repo;

  // The answer: from the export when the command has written it there, else from this server's last results.
  // A result of this server process is shown only to the login that asked it (docs/adr/0228).
  const viewer = await currentViewer();
  const recalled = answerId && questionVisible(viewer, answerId, false) ? recallResult(repo, answerId) : null;
  const exported = answerId ? await getNote(repo, answerId) : null;
  const answer: Note | null = exported?.kind === "answer" ? exported : (recalled?.answer ?? null);
  const questionId = answer ? str(answer.payload.question) : "";
  const questionNote = questionId ? ((await getNote(repo, questionId)) ?? (recalled?.question?.id === questionId ? recalled.question : null)) : null;
  const questionText = questionNote && typeof questionNote.payload.text === "string" ? questionNote.payload.text : null;
  const answerPersona = answer ? str(answer.payload.persona) : "";
  const rawScope = str(questionNote?.payload.scope);
  const separator = rawScope.indexOf(":");
  const scope = separator >= 0 && separator < rawScope.length - 1 && rawScope.slice(0, separator) !== "repo"
    ? rawScope
    : undefined;
  const asOf = str(questionNote?.payload.as_of) || undefined;
  const decisionBounds = scope || asOf ? { scope, asOf } : undefined;
  const cited = answer ? [...new Set(citedIds(answer.payload.blocks))] : [];
  const replaced = cited.length > 0 ? (await getNotesById(repo, cited)).filter((note) => !note.current) : [];

  const saved = questions.filter((question) => question.saved);
  const earlier = questions.filter((question) => !question.saved);
  const info = personaInfo(persona);
  const answerTitle = answer ? str(answer.payload.title, answer.summary) : "";
  const answerError = answer ? str(answer.payload.error) : "";
  const answeredAt = answer ? when(answer.valid_from) : "";

  return (
    <div className="flex flex-col gap-5">
      <Card id="question-panel" className="gap-4 px-6 py-6 sm:px-8">
        <div className="flex items-center gap-4">
          <Mascot mood="calm" size={56} />
          <div className="flex min-w-0 flex-col gap-1">
            <h1 className="text-2xl leading-tight font-semibold [overflow-wrap:anywhere]">Ask Checky about {name}</h1>
            <p className="text-[13px] text-muted-foreground">
              Asking as {info.label}. Without a question, {info.label} asks: {info.question}
            </p>
          </div>
        </div>
        {canAsk(viewer?.role) ? (
          <Suspense fallback={null}>
            <AskForm key={answerId ?? "new"} repo={repo} canSave={viewer?.role === "admin"} />
          </Suspense>
        ) : (
          <p className="text-sm text-muted-foreground">This login can read every answer, but it cannot ask. Use the login for asking.</p>
        )}
      </Card>

      {answerId ? (
        <Card id="answer" className="scroll-mt-6 gap-5 px-5 py-5 sm:px-6">
          {answer ? (
            <>
              <header className="flex min-w-0 flex-col gap-1.5">
                <h2 className="text-lg leading-snug font-semibold [overflow-wrap:anywhere]">{questionText ?? answerTitle}</h2>
                {questionText && answerTitle && answerTitle !== questionText ? <p className="text-sm text-muted-foreground">{answerTitle}</p> : null}
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                  {answerError ? null : <ModelTag type="llm" model={str(answer.payload.model)} />}
                  <span>for {personaLabel(answerPersona)}</span>
                  <span aria-hidden="true">·</span>
                  <span className="tabular-nums">{answeredAt ? `answered ${answeredAt}` : "answered with the last run of the pipeline"}</span>
                  <span aria-hidden="true">·</span>
                  {recalled?.usage ? (
                    <span className="inline-flex items-center gap-1 font-mono tabular-nums">
                      {formatInt(recalled.usage.input_tokens)} in, {formatInt(recalled.usage.output_tokens)} out, {formatCost(recalled.usage.cost_usd)}
                      <InfoTip label="About token use">Tokens and cost cover the whole ask run. It may have rebuilt earlier answers.</InfoTip>
                    </span>
                  ) : (
                    <span>
                      token use in <AppLink href={`/${repo}/runs`}>Runs and cost</AppLink>
                    </span>
                  )}
                  <span aria-hidden="true">·</span>
                  {exported ? (
                    <NoteLink repo={repo} id={answer.id} className="text-faint no-underline hover:text-primary" />
                  ) : (
                    <span>not in the export yet</span>
                  )}
                  {answerError ? null : (
                    <InfoTip label="What the model wrote">The model chose the blocks and wrote the title and the text. Numbers, graphs and code come from the board.</InfoTip>
                  )}
                </div>
              </header>
              {replaced.length > 0 ? (
                <Alert variant="warning" role="note">
                  <AlertTitle className="font-medium">
                    {replaced.length === 1
                      ? "1 of the notes this answer shows was replaced since it was written."
                      : `${replaced.length} of the notes this answer shows were replaced since it was written.`}
                  </AlertTitle>
                  <AlertDescription>
                    <ul className="m-0 mt-1 flex list-none flex-col gap-0.5 p-0">
                      {replaced.map((note) => (
                        <li key={note.id}>
                          <NoteLink repo={repo} id={note.id}>{note.summary}</NoteLink>
                        </li>
                      ))}
                    </ul>
                  </AlertDescription>
                </Alert>
              ) : null}
              {answerError ? (
                <Alert variant="warning" role="note">
                  <AlertTitle className="font-medium">No answer yet. The last try failed, and the question is asked again when the notes it found change.</AlertTitle>
                  {viewer?.role === "admin" ? <AlertDescription>Reason: {answerError}</AlertDescription> : null}
                </Alert>
              ) : (
                <ViewRenderer repo={repo} spec={answer.payload}
                  persona={persona} extraNotes={recalled?.notes} replacedNotes={replaced} decisionBounds={decisionBounds} />
              )}
            </>
          ) : (
            <EmptyState title="Answer not found" mood="oops" variant="plain" className="py-4">
              The answer <code>{answerId}</code> is not in the export, and this server did not create it. It may belong to an older export.
            </EmptyState>
          )}
        </Card>
      ) : null}

      {questions.length === 0 ? (
        <EmptyState title="No question asked yet" mood="calm">
          <p>Questions and their answers are notes on the board. After the first question they are listed here, and saved questions are answered again on every run.</p>
        </EmptyState>
      ) : (
        <PageGrid>
          <Panel title="Saved questions" description="Answered again on every run" span={5} id="saved" flush>
            {saved.length === 0 ? <p className="px-5 pb-5 text-[13px] text-muted-foreground">No question is saved.</p> : <QuestionList repo={repo} questions={saved} active={answerId} />}
          </Panel>
          <Panel title="Earlier questions" description="Newest first" span={7} id="earlier" flush>
            {earlier.length === 0 ? <p className="px-5 pb-5 text-[13px] text-muted-foreground">No other question in the export.</p> : <QuestionList repo={repo} questions={earlier} active={answerId} />}
          </Panel>
        </PageGrid>
      )}
    </div>
  );
}
