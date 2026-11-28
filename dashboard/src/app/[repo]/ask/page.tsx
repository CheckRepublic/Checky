import type { Metadata } from "next";
import { Suspense } from "react";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { EmptyState } from "@/components/EmptyState";
import { ModelTag } from "@/components/ModelText";
import { NoteLink } from "@/components/NoteLink";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { ViewRenderer } from "@/components/views/ViewRenderer";
import { askedQuestions, recallResult, type AskedQuestion } from "@/lib/ask";
import { getManifest, getNote, getNotesById } from "@/lib/board";
import { formatCost, formatDateTime, formatInt } from "@/lib/format";
import { rec, recList, str, strList } from "@/lib/payload";
import { PERSONAS, parsePersona, personaInfo } from "@/lib/persona";
import type { Note } from "@/lib/types";
import { canAsk, currentViewer, questionVisible } from "@/lib/viewer";

import { AskForm } from "./AskForm";
import styles from "./page.module.css";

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
    <ul className={styles.questions}>
      {questions.map((question) => {
        const implicit = PERSONAS.find((persona) => persona.id === question.persona)?.question;
        const answerHref = question.answer ? `/${repo}/ask?answer=${encodeURIComponent(question.answer.id)}` : null;
        const isActive = question.answer !== null && question.answer.id === active;
        return (
          <li key={question.note.id} className={`${styles.question} ${isActive ? styles.active : ""}`}>
            <div className={styles.questionHead}>
              <Chip>{personaLabel(question.persona)}</Chip>
              {question.saved ? <Chip tone="core" title="Answered again on every run">saved</Chip> : null}
              {question.saved && Date.parse(question.askedAt) === 0 ? <span className={styles.when}>from the repo file</span> : null}
              {question.text === null ? <Chip title="The question a persona asks without typing it">implicit</Chip> : null}
              <span className={styles.when}>{when(question.askedAt)}</span>
              <NoteLink repo={repo} id={question.note.id} className={styles.noteId} title="Open the question note" />
            </div>
            {answerHref ? (
              <AppLink href={answerHref} className={styles.questionText} scroll>
                {question.text ?? implicit ?? "Implicit question"}
              </AppLink>
            ) : (
              <span className={styles.questionText}>{question.text ?? implicit ?? "Implicit question"}</span>
            )}
            {question.answer && str(question.answer.payload.error) ? (
              <div className={styles.answerLine}>
                <span className="muted">No answer yet: the last try failed.</span>
                <span className={styles.when}>{when(question.answer.valid_from)}</span>
              </div>
            ) : question.answer ? (
              <div className={styles.answerLine}>
                <ModelTag type="llm" model={str(question.answer.payload.model)} />
                <span className={styles.answerTitle}>{str(question.answer.payload.title, question.answer.summary)}</span>
                <span className={styles.when}>{when(question.answer.valid_from)}</span>
              </div>
            ) : (
              <div className={styles.answerLine}>
                <span className="muted">No answer in the export.</span>
              </div>
            )}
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

  return (
    <div className="stack">
      <PageHeader eyebrow="Ask" title={`Ask about ${name}`} meta={<span>{personaInfo(persona).label} asks by default: {personaInfo(persona).question}</span>} />

      <div className="grid">
        <Panel title="Question" tag="runs checky ask on this machine" id="question-panel">
          {canAsk(viewer?.role) ? (
            <Suspense fallback={null}>
              <AskForm key={answerId ?? "new"} repo={repo} canSave={viewer?.role === "admin"} />
            </Suspense>
          ) : (
            <p className={styles.hint}>This login can read every answer, but it cannot ask. Use the login for asking.</p>
          )}
        </Panel>

        {answerId ? (
          <Panel title="Answer" tag={answer ? `for ${personaLabel(answerPersona)}` : undefined} id="answer">
            {answer ? (
              <>
                <header className={styles.answerHead}>
                  {questionText ? <p className={styles.asked}>{questionText}</p> : null}
                  <h3 className={styles.answerHeading}>{str(answer.payload.title, answer.summary)}</h3>
                  {str(answer.payload.error) ? null : (
                    <div className={styles.answerMeta}>
                      <ModelTag type="llm" model={str(answer.payload.model)} note="chose the blocks and wrote the title. Numbers, graphs and code come from the board." />
                    </div>
                  )}
                  <dl className={styles.facts}>
                    <div>
                      <dt>Answered</dt>
                      <dd>{when(answer.valid_from) || "with the last run of the pipeline"}</dd>
                    </div>
                    {recalled?.usage ? (
                      <>
                        <div>
                          <dt>Input tokens</dt>
                          <dd>{formatInt(recalled.usage.input_tokens)}</dd>
                        </div>
                        <div>
                          <dt>Output tokens</dt>
                          <dd>{formatInt(recalled.usage.output_tokens)}</dd>
                        </div>
                        <div>
                          <dt>Ask run cost</dt>
                          <dd>{formatCost(recalled.usage.cost_usd)}</dd>
                        </div>
                      </>
                    ) : (
                      <div>
                        <dt>Token use</dt>
                        <dd className={styles.plain}>
                          not recorded per question, see <AppLink href={`/${repo}/runs`}>Runs and cost</AppLink>
                        </dd>
                      </div>
                    )}
                    <div>
                      <dt>Note</dt>
                      <dd>{exported ? <NoteLink repo={repo} id={answer.id} /> : <span className={styles.plain}>not in the export yet</span>}</dd>
                    </div>
                  </dl>
                  {recalled?.usage ? <p className={styles.hint}>Tokens and cost cover the whole ask run. It may have rebuilt earlier answers.</p> : null}
                </header>
                {replaced.length > 0 ? (
                  <div className={styles.gone}>
                    <p>{replaced.length === 1
                      ? "1 of the notes this answer shows was replaced since it was written."
                      : `${replaced.length} of the notes this answer shows were replaced since it was written.`}</p>
                    <ul>
                      {replaced.map((note) => (
                        <li key={note.id}><NoteLink repo={repo} id={note.id}>{note.summary}</NoteLink></li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                {str(answer.payload.error) ? (
                  <div className={styles.gone}>
                    <p>No answer yet. The last try failed, and the question is asked again when the notes it found change.</p>
                    {viewer?.role === "admin" ? <p>Reason: {str(answer.payload.error)}</p> : null}
                  </div>
                ) : (
                  <ViewRenderer repo={repo} spec={answer.payload}
                    persona={persona} extraNotes={recalled?.notes} replacedNotes={replaced} decisionBounds={decisionBounds} />
                )}
              </>
            ) : (
              <p className={styles.gone}>
                The answer <code>{answerId}</code> is not in the export, and this server did not create it. It may belong to an older export.
              </p>
            )}
          </Panel>
        ) : null}

        {questions.length === 0 ? (
          <div className={styles.full}>
            <EmptyState title="No question asked yet" mood="calm">
              <p>Questions and their answers are notes on the board. After the first question they are listed here, and saved questions are answered again on every run.</p>
            </EmptyState>
          </div>
        ) : (
          <>
            <Panel title="Saved questions" tag="answered again on every run" span={5} id="saved">
              {saved.length === 0 ? <p className="muted">No question is saved.</p> : <QuestionList repo={repo} questions={saved} active={answerId} />}
            </Panel>
            <Panel title="Earlier questions" tag="newest first" span={7} id="earlier">
              {earlier.length === 0 ? <p className="muted">No other question in the export.</p> : <QuestionList repo={repo} questions={earlier} active={answerId} />}
            </Panel>
          </>
        )}
      </div>
    </div>
  );
}
