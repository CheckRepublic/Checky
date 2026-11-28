import { VERDICT_LABEL, sourceLabel, sourceTitle, type Verdict } from "@/lib/drift";
import type { Note } from "@/lib/types";

import { VerdictChip } from "./DriftMarks";
import { NoteLink } from "./NoteLink";

interface VerdictCellProps {
  repo: string;
  verdict: Verdict | undefined;
  /** All notes by id, to name the notes the verdict rests on. */
  notes: ReadonlyMap<string, Note>;
  /** Counts the notes of the basis and does not list them. For long tables. */
  compact?: boolean;
}

const plural = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`;

/** The verdict of the decision model on a drift item, with the notes it rests on. */
export function VerdictCell({ repo, verdict, notes, compact = false }: VerdictCellProps) {
  if (!verdict) {
    return (
      <span className="text-[13px] text-faint" title="The decision model classifies only the largest drift items of a pair">
        not classified
      </span>
    );
  }
  if (compact) {
    const basis = verdict.basis.map((id) => notes.get(id)).filter((note): note is Note => note !== undefined);
    const changes = basis.filter((note) => note.kind === "change").length;
    const decisions = basis.filter((note) => note.kind === "adr" || note.kind === "rule").length;
    return (
      <span className="flex min-w-36 flex-col items-start gap-1">
        <NoteLink repo={repo} id={verdict.note.id} title={`Open the verdict with its basis: ${basis.map(sourceLabel).join(", ") || "no change or decision found"}`}>
          <VerdictChip value={verdict.verdict} label={VERDICT_LABEL[verdict.verdict] ?? verdict.verdict} confidence={verdict.confidence} />
        </NoteLink>
        <span className="text-xs text-faint">
          {verdict.basis.length === 0
            ? "no change or decision found"
            : `based on ${[changes > 0 ? plural(changes, "change", "changes") : "", decisions > 0 ? plural(decisions, "decision", "decisions") : ""].filter(Boolean).join(" and ") || plural(verdict.basis.length, "note", "notes")}`}
        </span>
        {verdict.againstDerivedAdr ? <span className="max-w-[30ch] text-xs text-muted-foreground">against a derived decision: a signal, not a violation</span> : null}
      </span>
    );
  }
  return (
    <span className="flex min-w-36 flex-col items-start gap-1">
      <NoteLink repo={repo} id={verdict.note.id} title="Open the verdict with its trace">
        <VerdictChip value={verdict.verdict} label={VERDICT_LABEL[verdict.verdict] ?? verdict.verdict} confidence={verdict.confidence} />
      </NoteLink>
      {verdict.basis.length > 0 ? (
        <span className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
          <span className="text-xs text-faint">based on</span>
          {verdict.basis.map((id) => {
            const note = notes.get(id);
            return note ? (
              <NoteLink key={id} repo={repo} id={id} className="font-mono text-xs whitespace-nowrap" title={sourceTitle(note)}>
                {sourceLabel(note)}
              </NoteLink>
            ) : (
              <span key={id} className="text-xs text-faint" title={`${id} is not in the export`}>
                a note outside the export
              </span>
            );
          })}
        </span>
      ) : (
        <span className="text-xs text-faint">no change or decision found</span>
      )}
      {verdict.againstDerivedAdr ? <span className="max-w-[30ch] text-xs text-muted-foreground">deviates from a derived decision: a signal, not a violation</span> : null}
    </span>
  );
}
