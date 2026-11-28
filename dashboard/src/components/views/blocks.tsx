import type { ReactNode } from "react";

import { CodeExcerpt } from "@/components/CodeExcerpt";
import { MascotCallout } from "@/components/MascotCallout";
import { ModelTag } from "@/components/ModelText";
import { NoteRef } from "@/components/NoteRef";
import { githubUrl } from "@/lib/format";
import { num, str } from "@/lib/payload";
import type { Note } from "@/lib/types";

import styles from "./views.module.css";

/** Children one below the other. The Stack component of a view spec. */
export function Stack({ children }: { children: ReactNode }) {
  return <div className={styles.stack}>{children}</div>;
}

/** The lines of a code.span note, with a link to the note and to GitHub. */
export function CodeSpanBlock({ repo, note, github }: { repo: string; note: Note; github: string }) {
  const payload = note.payload;
  return (
    <div className={styles.codeBlock}>
      <CodeExcerpt
        path={str(payload.path, note.locator?.path ?? "")}
        start={num(payload.start) ?? note.locator?.start ?? 1}
        end={num(payload.end) ?? note.locator?.end}
        text={str(payload.text)}
        language={str(payload.language) || null}
        commit={str(payload.commit) || note.locator?.commit}
        url={str(payload.url) || githubUrl(github, note.locator)}
        maxLines={60}
      />
      <NoteRef repo={repo} note={note} id={note.id} />
    </div>
  );
}

interface CalloutBlockProps {
  repo: string;
  note: Note | null;
  id: string;
  /** Sentence written by the model for this view. Without it Checky says the summary of the note. */
  text?: string;
}

/** Checky pointing at a note. A sentence the model wrote carries the mark. */
export function CalloutBlock({ repo, note, id, text }: CalloutBlockProps) {
  return (
    <div className={styles.calloutBlock}>
      <MascotCallout repo={repo} note={note ?? id} text={text || undefined} />
      {text ? (
        <span className={styles.calloutMark}>
          <ModelTag type="llm" note="sentence of the answer" />
        </span>
      ) : null}
    </div>
  );
}
