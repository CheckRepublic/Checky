import type { ReactNode } from "react";

import { formatDate } from "@/lib/format";
import { LEVEL_NAME } from "@/lib/levels";
import type { Note, ThinkerType } from "@/lib/types";
import { cn } from "@/lib/utils";

import { Chip } from "./Chip";
import { NoteLink } from "./NoteLink";

interface NoteCardProps {
  repo: string;
  note: Note;
  /** Type of the thinker that wrote the note. Model-written notes get a stripe on the left edge. */
  thinkerType?: ThinkerType;
  /** A line above the summary, for example how this note relates to another one. */
  lead?: ReactNode;
  /** Extra content below the summary, for example a code excerpt. */
  children?: ReactNode;
  /** "brief" keeps only the kind and, for model-written notes, a small LLM mark, for summary pages. Default: "full". */
  meta?: "full" | "brief";
}

// Deterministic notes are the quiet default and get no stripe, so the stripe alone says "a model wrote this".
const STRIPE: Partial<Record<ThinkerType, string>> = {
  llm: "border-l-[3px] border-l-llm-strong",
  decision_model: "border-l-[3px] border-dashed border-l-dm-border",
};

/** One note in a list: the summary as a link to its trace page, one quiet meta line, and optional content. */
export function NoteCard({ repo, note, thinkerType, lead, children, meta = "full" }: NoteCardProps) {
  const subjects = note.subject.slice(0, 2);
  return (
    <article className={cn("flex min-w-0 flex-col gap-1.5 rounded-lg bg-card px-4 py-3 shadow-card", thinkerType ? STRIPE[thinkerType] : null)}>
      {lead ? <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">{lead}</div> : null}
      <div className="flex items-start gap-2">
        <NoteLink repo={repo} id={note.id} className="min-w-0 flex-1 text-sm leading-snug font-medium [overflow-wrap:anywhere]">
          {note.summary || "(no summary)"}
        </NoteLink>
        {note.status === "rejected" ? <Chip tone="danger">rejected</Chip> : null}
      </div>
      {children}
      {meta === "brief" ? (
        <div className="flex flex-wrap items-center gap-x-1.5 text-xs text-faint">
          <span className="font-mono">{note.kind}</span>
          {thinkerType === "llm" ? (
            <>
              <span aria-hidden="true">·</span>
              <span className="text-llm" title={note.thinker ? `Written by ${note.thinker}, a language model` : "Written by a language model"}>
                LLM
              </span>
            </>
          ) : null}
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs text-faint">
          <span title={LEVEL_NAME[note.level]}>E{note.level}</span>
          <span aria-hidden="true">·</span>
          <span className="font-mono">{note.kind}</span>
          {note.thinker ? (
            <>
              <span aria-hidden="true">·</span>
              <span className={cn("font-mono", thinkerType === "llm" && "text-llm")}>{note.thinker}</span>
            </>
          ) : null}
          {subjects.map((subject) => (
            <span key={`${subject.type}:${subject.ref}`} className="inline-flex max-w-[24ch] min-w-0 items-center gap-1.5" title={`${subject.type}: ${subject.ref}`}>
              <span aria-hidden="true">·</span>
              <span className="truncate font-mono">{subject.ref}</span>
            </span>
          ))}
          {note.subject.length > 2 ? <span>+{note.subject.length - 2}</span> : null}
          {note.status !== "active" && note.status !== "rejected" ? (
            <>
              <span aria-hidden="true">·</span>
              <span>{note.status}</span>
            </>
          ) : null}
          {note.confidence !== null ? (
            <>
              <span aria-hidden="true">·</span>
              <span className="tabular-nums" title="Confidence">
                conf {note.confidence.toFixed(2)}
              </span>
            </>
          ) : null}
          {note.valid_from ? (
            <>
              <span aria-hidden="true">·</span>
              <span className="tabular-nums">{formatDate(note.valid_from)}</span>
            </>
          ) : null}
        </div>
      )}
    </article>
  );
}
