import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { ModuleList } from "@/components/DriftMarks";
import { NoteLink } from "@/components/NoteLink";
import { Panel } from "@/components/Panel";
import { shownCount, toItem, type Changepoint, type PairInfo } from "@/lib/drift";
import { formatDate, formatInt } from "@/lib/format";
import { str, strList } from "@/lib/payload";
import type { Note } from "@/lib/types";

import { measureClass, titleLink } from "./shared";

interface ChangepointsProps {
  repo: string;
  points: readonly Changepoint[];
  pair: PairInfo;
  notes: ReadonlyMap<string, Note>;
  /** All decisions; the drafts derived from a changepoint are listed with it. */
  decisions: readonly Note[];
}

/** The steps of the history in which the module graph changed much more than in the others. */
export function Changepoints({ repo, points, pair, notes, decisions }: ChangepointsProps) {
  const inPair = (point: Changepoint) => Boolean(pair.from && pair.to && point.windowFrom >= pair.from.date && point.windowTo <= pair.to.date);
  const draftsOf = (point: Changepoint): Note[] => decisions.filter((note) => str(note.payload.changepoint) === point.note.id || strList(note.payload.sources).includes(point.note.id));

  return (
    <Panel
      title="Changepoints"
      description={points.length === 0 ? "None stands out" : `${points.length} ${points.length === 1 ? "step stands" : "steps stand"} out`}
      info="A changepoint is a step between two neighbouring snapshots whose module graph changed much more than the median step."
      id="changepoints"
    >
      {points.length === 0 ? (
        <p className="text-[13px] text-muted-foreground">No step between two neighbouring snapshots stands out from the others.</p>
      ) : (
        <ol className="m-0 grid list-none grid-cols-[repeat(auto-fit,minmax(min(100%,26rem),1fr))] gap-x-8 gap-y-5 p-0">
          {points.map((point) => {
            const drafts = draftsOf(point);
            const largest = point.items.map((id) => notes.get(id)).filter((note): note is Note => note !== undefined);
            return (
              <li key={point.note.id} className="grid grid-cols-1 gap-3 md:grid-cols-[7.5rem_minmax(0,1fr)] md:gap-4">
                <div className="flex flex-col gap-0.5 self-start border-l-[3px] border-warning-strong pl-2.5 text-xs">
                  <span className="font-mono text-foreground">
                    {point.labelFrom} to {point.labelTo}
                  </span>
                  <span className="text-muted-foreground tabular-nums">{formatDate(point.windowFrom)}</span>
                  <span className="text-muted-foreground tabular-nums">{formatDate(point.windowTo)}</span>
                  <span className="text-faint">{inPair(point) ? "inside this pair" : "outside this pair"}</span>
                </div>
                <div className="flex min-w-0 flex-col items-start gap-1.5">
                  <NoteLink repo={repo} id={point.note.id} className={titleLink} title="Open the changepoint with its trace">
                    {formatInt(point.itemCount)} {point.itemCount === 1 ? "difference" : "differences"} in the module graph
                    {point.median !== null && point.median > 0 ? `, ${(point.score / point.median).toFixed(1)} times the median step` : ""}
                  </NoteLink>
                  <span className={measureClass}>
                    score {point.score.toFixed(2)} per quarter
                    {point.median !== null ? `, median ${point.median.toFixed(2)} over ${point.steps ?? "?"} steps` : ", too few steps for a median"}
                  </span>
                  {point.modules.length > 0 ? <ModuleList modules={point.modules} max={8} /> : null}
                  <ul className="m-0 flex w-full list-none flex-col gap-0.5 p-0 text-[13px]">
                    {largest.slice(0, 4).map((note) => (
                      <li key={note.id}>
                        <NoteLink repo={repo} id={note.id} title={note.summary}>
                          {toItem(note).title}
                        </NoteLink>
                      </li>
                    ))}
                    {point.itemCount > Math.min(4, largest.length) ? <li className="text-xs text-faint">{shownCount(Math.min(4, largest.length), point.itemCount)}</li> : null}
                  </ul>
                  {drafts.map((draft) => (
                    <span key={draft.id} className="inline-flex flex-wrap items-baseline gap-x-2 gap-y-1 text-[13px]">
                      <Chip tone="llm" title="A reasoned guess written from the history, not confirmed by a human">
                        draft decision
                      </Chip>
                      <AppLink href={`/${repo}/adrs#adr-${draft.id}`}>{str(draft.payload.title, draft.summary)}</AppLink>
                    </span>
                  ))}
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </Panel>
  );
}
