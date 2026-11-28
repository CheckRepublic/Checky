import type { ReactNode } from "react";

import type { MascotMood, MascotVariant } from "@/lib/mascot";
import type { Note } from "@/lib/types";

import { KindChip } from "./KindChip";
import { LevelChip } from "./LevelChip";
import { Mascot } from "./Mascot";
import styles from "./MascotCallout.module.css";
import { NoteLink } from "./NoteLink";

interface MascotCalloutProps {
  /** Needed to build the link to the note. */
  repo?: string;
  /** The note Checky points at, or its id. Without a note the bubble is plain text. */
  note?: Note | string | null;
  mood?: MascotMood;
  /** What Checky says. Default: the summary of the note. */
  text?: ReactNode;
  variant?: MascotVariant;
  size?: number;
}

/** Checky with a speech bubble. The sentence in the bubble links to the note it is about. */
export function MascotCallout({ repo, note, mood = "attentive", text, variant, size = 72 }: MascotCalloutProps) {
  const id = typeof note === "string" ? note : note?.id;
  const full = typeof note === "object" && note !== null ? note : null;
  const sentence = text ?? full?.summary ?? "";

  return (
    <div className={styles.callout}>
      <Mascot mood={mood} variant={variant} size={size} />
      <div className={styles.bubble}>
        {repo && id ? (
          <NoteLink repo={repo} id={id} className={styles.sentence}>
            {sentence}
          </NoteLink>
        ) : (
          <p className={styles.sentence}>{sentence}</p>
        )}
        {repo && id ? (
          <div className={styles.meta}>
            {full ? (
              <>
                <LevelChip level={full.level} />
                <KindChip kind={full.kind} />
              </>
            ) : null}
            <NoteLink repo={repo} id={id} className={styles.more}>
              Show the trace
            </NoteLink>
          </div>
        ) : null}
      </div>
    </div>
  );
}
