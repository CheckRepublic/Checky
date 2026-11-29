import type { ReactNode } from "react";

import { CodeExcerpt } from "@/components/CodeExcerpt";
import { MascotCallout } from "@/components/MascotCallout";
import { NoteRef } from "@/components/NoteRef";
import { surfaceInset } from "@/components/surface";
import { githubUrl } from "@/lib/format";
import { num, str } from "@/lib/payload";
import type { Note } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Frame of a generic block: its caption on top, then the drawing. */
export const blockFrame = "m-0 flex min-w-0 flex-col gap-3";

/** The quiet line a block shows instead of its drawing when there is nothing to draw. */
export function BlockEmpty({ children, className }: { children: ReactNode; className?: string }) {
  return <p className={cn(surfaceInset, "text-[13px] text-muted-foreground", className)}>{children}</p>;
}

/** Children one below the other. The Stack component of a view spec. */
export function Stack({ children }: { children: ReactNode }) {
  return <div className="flex min-w-0 flex-col gap-5">{children}</div>;
}

/** Two or three small blocks side by side; below each other where the board is narrow. The Columns of a view spec. */
export function Columns({ children }: { children: ReactNode }) {
  return <div className="grid min-w-0 grid-cols-[repeat(auto-fit,minmax(min(100%,300px),1fr))] items-start gap-x-6 gap-y-5">{children}</div>;
}

/** A heading above the blocks that belong together. The Section of a view spec. */
export function Section({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <section className="flex min-w-0 flex-col gap-4 border-t border-border pt-4">
      <h3 className="text-base leading-snug font-semibold text-foreground">{title}</h3>
      {children}
    </section>
  );
}

/** Several measures over the same axis: a small chart each, side by side, under one heading. */
export function ChartGroup({ title, children }: { title?: string; children?: ReactNode }) {
  return (
    <div className={blockFrame}>
      {title ? <p className="text-sm leading-snug font-semibold text-foreground">{title}</p> : null}
      <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,230px),1fr))] gap-x-6 gap-y-5">{children}</div>
    </div>
  );
}

/** The lines of a code.span note, with a link to the note and to GitHub. */
export function CodeSpanBlock({ repo, note, github }: { repo: string; note: Note; github: string }) {
  const payload = note.payload;
  return (
    <div className="flex min-w-0 flex-col gap-1.5 text-[13px]">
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

/**
 * Checky pointing at a note. A sentence the model wrote is not tagged again here: the answer that holds
 * this block carries Checky's mark once at its head.
 */
export function CalloutBlock({ repo, note, id, text }: CalloutBlockProps) {
  return (
    <div className="flex min-w-0 flex-col">
      <MascotCallout repo={repo} note={note ?? id} text={text || undefined} />
    </div>
  );
}
