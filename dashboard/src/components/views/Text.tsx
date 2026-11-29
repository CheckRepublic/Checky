import { NoteRef } from "@/components/NoteRef";
import type { Note } from "@/lib/types";
import { Fragment } from "react";

import { CodeSpans } from "@/components/CodeSpans";
import { MODEL_FRAME } from "@/components/ModelText";
import { cn } from "@/lib/utils";

/** Words between two stars stand out; the rest is model text with names of code in back-ticks. */
function Marked({ text }: { text: string }) {
  const parts = text.split(/\*\*([^*\n]+)\*\*/);
  return (
    <>
      {parts.map((part, index) =>
        index % 2 === 1 ? (
          <strong key={index} className="font-semibold">
            <CodeSpans text={part} />
          </strong>
        ) : (
          <Fragment key={index}>
            <CodeSpans text={part} />
          </Fragment>
        ),
      )}
    </>
  );
}

/** The link under a text names its note in a line or two; the whole summary is on the page of the note. */
const shortSummary = (note: Note | null): string | undefined =>
  note && note.summary.length > 150 ? `${note.summary.slice(0, 147).trimEnd()}...` : undefined;

const ITEM = /^\s*[-*•]\s+/;

/** A paragraph, with the lines that start with "- " as a list. */
function Paragraph({ text }: { text: string }) {
  const lines = text.split("\n").map((line) => line.trim()).filter(Boolean);
  const groups: { list: boolean; lines: string[] }[] = [];
  for (const line of lines) {
    const list = ITEM.test(line);
    const last = groups.at(-1);
    if (last && last.list === list) last.lines.push(line);
    else groups.push({ list, lines: [line] });
  }
  return (
    <>
      {groups.map((group, index) =>
        group.list ? (
          <ul key={index} className="m-0 flex list-disc flex-col gap-1 pl-5 text-sm leading-relaxed text-foreground marker:text-llm-strong">
            {group.lines.map((line, item) => (
              <li key={item}>
                <Marked text={line.replace(ITEM, "")} />
              </li>
            ))}
          </ul>
        ) : (
          <p key={index} className="text-sm leading-relaxed text-foreground">
            <Marked text={group.lines.join(" ").replace(/^#{1,4}\s+/, "")} />
          </p>
        ),
      )}
    </>
  );
}

interface TextProps {
  repo: string;
  text: string;
  /** Notes the text is about, in the order of the spec. null: the id is unknown. exported false: the note has no page yet. */
  notes?: readonly { id: string; note: Note | null; exported?: boolean }[];
}

/**
 * Plain text of a view, the notes it rests on linked below. Checky says it, a model wrote it: the amber
 * stripe says so. The mark with the model name is shown once, at the head of the answer, not on every paragraph.
 */
export function Text({ repo, text, notes = [] }: TextProps) {
  const paragraphs = text
    .split(/\n{2,}/)
    .map((part) => part.trim())
    .filter(Boolean);
  return (
    <div className={cn(MODEL_FRAME.llm, "flex min-w-0 flex-col gap-2.5 rounded-r-lg px-4 py-3")} title="Checky wrote this with a model, from measured facts">
      <div className="flex max-w-[80ch] flex-col gap-2 [overflow-wrap:anywhere]">
        {paragraphs.map((paragraph, index) => (
          <Paragraph key={index} text={paragraph} />
        ))}
      </div>
      {notes.length > 0 ? (
        <ul className="m-0 flex list-none flex-col gap-1 p-0 text-[13px]" aria-label="Notes this text is about">
          {notes.map((entry) => (
            <li key={entry.id}>
              <NoteRef repo={repo} note={entry.note} id={entry.id} unlinked={entry.exported === false} label={shortSummary(entry.note)} />
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
