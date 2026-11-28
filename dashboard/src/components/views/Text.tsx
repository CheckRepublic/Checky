import { ModelText } from "@/components/ModelText";
import { NoteRef } from "@/components/NoteRef";
import type { Note } from "@/lib/types";

import styles from "./views.module.css";

interface TextProps {
  repo: string;
  text: string;
  /** Notes the text is about, in the order of the spec. null: the id is unknown. exported false: the note has no page yet. */
  notes?: readonly { id: string; note: Note | null; exported?: boolean }[];
}

/** Plain text of a view. A model wrote it, so it carries the mark; the notes it rests on are linked below. */
export function Text({ repo, text, notes = [] }: TextProps) {
  const paragraphs = text
    .split(/\n{2,}/)
    .map((part) => part.trim())
    .filter(Boolean);
  return (
    <div className={styles.block}>
      <ModelText type="llm" note="text of the answer">
        {paragraphs.map((paragraph, index) => (
          <p key={index} className={styles.prose}>
            {paragraph}
          </p>
        ))}
      </ModelText>
      {notes.length > 0 ? (
        <ul className={styles.refs} aria-label="Notes this text is about">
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
