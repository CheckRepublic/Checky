import { AppLink } from "@/components/AppLink";
import { Magnitude } from "@/components/DriftMarks";
import { Fold } from "@/components/Fold";
import { NoteLink } from "@/components/NoteLink";
import { VerdictCell } from "@/components/VerdictCell";
import { shownCount, type DriftItem, type Verdict } from "@/lib/drift";
import { formatInt } from "@/lib/format";
import type { Note } from "@/lib/types";

import { driftHref, linkSmall, measureClass, measureLine, stepClass, stepName, titleLink, type DriftState } from "./shared";

/** Rows before the reader asks for all. */
const SHORT_ROWS = 5;

interface DirectionListProps {
  state: DriftState;
  id: "better" | "worse";
  /** Exported items of this direction, largest first. */
  items: readonly DriftItem[];
  /** All differences of this direction, also the ones the export holds no detail for. */
  measured: number;
  verdicts: ReadonlyMap<string, Verdict>;
  notes: ReadonlyMap<string, Note>;
  /** In a range of summed steps: the step of each item, by note frame. */
  stepNames?: ReadonlyMap<string, string>;
}

/**
 * The items that got better or worse, behind a fold under their count. `?show=worse#worse` (the
 * address the expand link writes) opens the fold with every exported item.
 */
export function DirectionList({ state, id, items, measured, verdicts, notes, stepNames }: DirectionListProps) {
  const word = id === "worse" ? "worse" : "better";
  // A quiet line keeps the anchor alive, so an old #worse or #better link still lands here.
  if (measured === 0) return <p id={id} className="scroll-mt-24 text-sm text-muted-foreground">No measurement got {word} in this pair.</p>;
  if (items.length === 0) return <p id={id} className="scroll-mt-24 text-sm text-muted-foreground">The export does not list the {formatInt(measured)} that got {word} one by one.</p>;
  const all = state.show === id;
  const rows = all ? items : items.slice(0, SHORT_ROWS);
  const coverage = shownCount(rows.length, measured);
  return (
    <Fold id={id} open={all || undefined} className="scroll-mt-24" summary={id === "worse" ? "Got worse" : "Got better"} count={formatInt(measured)}>
      <ul className="m-0 flex list-none flex-col divide-y divide-border p-0">
        {rows.map((item) => (
          <li key={item.note.id} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1.5 py-2.5 first:pt-0 last:pb-0">
            <span className="flex min-w-0 flex-[1_1_14rem] flex-col gap-0.5">
              <NoteLink repo={state.repo} id={item.note.id} className={titleLink} title={item.note.summary}>
                {item.title}
              </NoteLink>
              {measureLine(item) ? <span className={measureClass}>{measureLine(item)}</span> : null}
              {stepName(item, stepNames) ? <span className={stepClass}>in {stepName(item, stepNames)}</span> : null}
            </span>
            <span className="flex flex-[0_1_11rem] flex-col items-start gap-1">
              <Magnitude value={item.magnitude} label="of the system" />
              {verdicts.has(item.note.id) ? <VerdictCell repo={state.repo} verdict={verdicts.get(item.note.id)} notes={notes} compact /> : null}
            </span>
          </li>
        ))}
      </ul>
      {coverage || items.length > SHORT_ROWS ? (
        <p className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-t border-border pt-3 text-xs text-muted-foreground">
          <span>{coverage}</span>
          {items.length > SHORT_ROWS ? (
            <AppLink href={driftHref(state, { show: all ? "" : id }, id)} scroll={false} className={linkSmall}>
              {all ? `Show the ${SHORT_ROWS} largest only` : `Show ${formatInt(items.length)} exported items`}
            </AppLink>
          ) : null}
        </p>
      ) : null}
    </Fold>
  );
}
