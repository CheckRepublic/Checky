import type { ReactNode } from "react";

import { formatDate } from "@/lib/format";
import type { Note, ThinkerType } from "@/lib/types";

import { Chip } from "./Chip";
import { KindChip } from "./KindChip";
import { LevelChip } from "./LevelChip";
import styles from "./NoteCard.module.css";
import { NoteLink } from "./NoteLink";
import { ThinkerChip } from "./ThinkerChip";

interface NoteCardProps {
  repo: string;
  note: Note;
  /** Type of the thinker that wrote the note. It sets the colour of the left edge. */
  thinkerType?: ThinkerType;
  /** A line above the summary, for example how this note relates to another one. */
  lead?: ReactNode;
  /** Extra content below the summary, for example a code excerpt. */
  children?: ReactNode;
}

const STATUS_TONE = {
  proposed: "neutral",
  active: "neutral",
  stale: "neutral",
  superseded: "neutral",
  rejected: "out",
} as const;

/** One note in a list: level, kind, summary as a link to the trace page, and who wrote it. */
export function NoteCard({ repo, note, thinkerType, lead, children }: NoteCardProps) {
  return (
    <article className={`${styles.card} ${thinkerType ? styles[thinkerType] : ""}`}>
      {lead ? <div className={styles.lead}>{lead}</div> : null}
      <div className={styles.head}>
        <LevelChip level={note.level} />
        <KindChip kind={note.kind} />
        {note.status !== "active" ? <Chip tone={STATUS_TONE[note.status] ?? "neutral"}>{note.status}</Chip> : null}
        <NoteLink repo={repo} id={note.id} className={styles.id} />
      </div>
      <NoteLink repo={repo} id={note.id} className={styles.summary}>
        {note.summary || "(no summary)"}
      </NoteLink>
      {children}
      <div className={styles.foot}>
        {note.subject.slice(0, 4).map((subject) => (
          <span key={`${subject.type}:${subject.ref}`} className={styles.subject} title={`${subject.type}: ${subject.ref}`}>
            <span className={styles.subjectType}>{subject.type}</span>
            {subject.ref}
          </span>
        ))}
        {note.subject.length > 4 ? <span className={styles.rest}>+{note.subject.length - 4}</span> : null}
        <span className={styles.spacer} />
        {note.thinker ? <ThinkerChip thinker={note.thinker} type={thinkerType} /> : null}
        {note.confidence !== null ? (
          <span className={styles.rest} title="Confidence">
            conf {note.confidence.toFixed(2)}
          </span>
        ) : null}
        {note.valid_from ? <span className={styles.rest}>{formatDate(note.valid_from)}</span> : null}
      </div>
    </article>
  );
}
