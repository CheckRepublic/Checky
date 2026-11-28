import { VERDICT_LABEL, sourceLabel, sourceTitle, type Verdict } from "@/lib/drift";
import type { Note } from "@/lib/types";

import { VerdictChip } from "./DriftMarks";
import { NoteLink } from "./NoteLink";
import styles from "./VerdictCell.module.css";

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
      <span className="faint" title="The decision model classifies only the largest drift items of a pair">
        not classified
      </span>
    );
  }
  if (compact) {
    const basis = verdict.basis.map((id) => notes.get(id)).filter((note): note is Note => note !== undefined);
    const changes = basis.filter((note) => note.kind === "change").length;
    const decisions = basis.filter((note) => note.kind === "adr" || note.kind === "rule").length;
    return (
      <span className={styles.cell}>
        <NoteLink repo={repo} id={verdict.note.id} title={`Open the verdict with its basis: ${basis.map(sourceLabel).join(", ") || "no change or decision found"}`}>
          <VerdictChip value={verdict.verdict} label={VERDICT_LABEL[verdict.verdict] ?? verdict.verdict} confidence={verdict.confidence} />
        </NoteLink>
        <span className={styles.label}>
          {verdict.basis.length === 0
            ? "no change or decision found"
            : `based on ${[changes > 0 ? plural(changes, "change", "changes") : "", decisions > 0 ? plural(decisions, "decision", "decisions") : ""].filter(Boolean).join(" and ") || plural(verdict.basis.length, "note", "notes")}`}
        </span>
        {verdict.againstDerivedAdr ? <span className={styles.signal}>against a derived decision: a signal, not a violation</span> : null}
      </span>
    );
  }
  return (
    <span className={styles.cell}>
      <NoteLink repo={repo} id={verdict.note.id} title="Open the verdict with its trace">
        <VerdictChip value={verdict.verdict} label={VERDICT_LABEL[verdict.verdict] ?? verdict.verdict} confidence={verdict.confidence} />
      </NoteLink>
      {verdict.basis.length > 0 ? (
        <span className={styles.basis}>
          <span className={styles.label}>based on</span>
          {verdict.basis.map((id) => {
            const note = notes.get(id);
            return note ? (
              <NoteLink key={id} repo={repo} id={id} className={styles.source} title={sourceTitle(note)}>
                {sourceLabel(note)}
              </NoteLink>
            ) : (
              <span key={id} className={styles.label} title={`${id} is not in the export`}>
                a note outside the export
              </span>
            );
          })}
        </span>
      ) : (
        <span className={styles.label}>no change or decision found</span>
      )}
      {verdict.againstDerivedAdr ? <span className={styles.signal}>deviates from a derived decision: a signal, not a violation</span> : null}
    </span>
  );
}
