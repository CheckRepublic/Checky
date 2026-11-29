import { NoteRef } from "@/components/NoteRef";
import type { Note } from "@/lib/types";
import { CodeSpans } from "@/components/CodeSpans";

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
    <div className="flex min-w-0 flex-col gap-2.5 rounded-r-lg border-l-[3px] border-llm-strong bg-llm-bg px-4 py-3" title="Checky wrote this with a model, from measured facts">
      <div className="flex max-w-[80ch] flex-col gap-2 [overflow-wrap:anywhere]">
        {paragraphs.map((paragraph, index) => (
          <p key={index} className="text-[15px] leading-relaxed text-foreground">
            <CodeSpans text={paragraph} />
          </p>
        ))}
      </div>
      {notes.length > 0 ? (
        <ul className="m-0 flex list-none flex-col gap-1 p-0 text-[13px]" aria-label="Notes this text is about">
          {notes.map((entry) => (
            <li key={entry.id}>
              <NoteRef repo={repo} note={entry.note} id={entry.id} unlinked={entry.exported === false} />
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
