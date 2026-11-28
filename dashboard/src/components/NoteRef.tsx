import type { Note } from "@/lib/types";

import { KindChip } from "./KindChip";
import { LevelChip } from "./LevelChip";
import { NoteLink } from "./NoteLink";
import styles from "./NoteRef.module.css";

interface NoteRefProps {
  repo: string;
  /** The note, or null when only its id is known. */
  note: Note | null;
  id: string;
  /** Link text. Default: the summary of the note. */
  label?: string;
  /** Leaves out the level and kind chips. */
  bare?: boolean;
  /** The note is known but has no page yet, for example a note from the output of the ask command. */
  unlinked?: boolean;
}

/** One line that mentions a note: level, kind and the summary as a link to its trace page. */
export function NoteRef({ repo, note, id, label, bare = false, unlinked = false }: NoteRefProps) {
  if (!note) {
    return (
      <span className={styles.missing}>
        <code>{id}</code> is not in the export
      </span>
    );
  }
  return (
    <span className={styles.ref}>
      {bare ? null : (
        <span className={styles.chips}>
          <LevelChip level={note.level} />
          <KindChip kind={note.kind} />
        </span>
      )}
      {unlinked ? (
        <span>
          {label ?? (note.summary || note.id)} <span className={styles.missing}>(not in the export yet)</span>
        </span>
      ) : (
        <NoteLink repo={repo} id={note.id} className={styles.link} title={note.summary}>
          {label ?? (note.summary || note.id)}
        </NoteLink>
      )}
    </span>
  );
}
