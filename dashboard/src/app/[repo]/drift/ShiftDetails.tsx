import type { ReactNode } from "react";

import { DirectionMark, LocationList, Magnitude, ModuleList } from "@/components/DriftMarks";
import { Fold } from "@/components/Fold";
import { NoteLink } from "@/components/NoteLink";
import { VerdictCell } from "@/components/VerdictCell";
import { linkedChanges, pullRequestUrl, sourceLabel, sourceTitle, type CodeLine, type DriftItem, type PairInfo, type Verdict } from "@/lib/drift";
import type { CauseEntry } from "@/lib/driftCause";
import { formatInt, lineRange } from "@/lib/format";
import { num, recList, str } from "@/lib/payload";
import type { Note } from "@/lib/types";

import { CauseList } from "./IntroducedBy";
import { commitOf, placesOf, tail } from "./shared";

interface ShiftDetailsProps {
  repo: string;
  item: DriftItem;
  pair: PairInfo;
  github?: string;
  /** The code.span lines evidence attached to the item. */
  lines: readonly CodeLine[];
  verdict?: Verdict;
  notes: ReadonlyMap<string, Note>;
  /** The changes that last touched its import lines, from the drift.cause note of the pair. */
  causes?: readonly CauseEntry[];
}

const label = "text-xs text-faint";

/** Which imports came and which went behind an edge whose weight barely moved. */
function Imports({ item }: { item: DriftItem }) {
  const added = recList(item.measures.added);
  const removed = recList(item.measures.removed);
  if (added.length === 0 && removed.length === 0) return null;
  const row = (title: string, entries: typeof added, verb: string, total: number | null) => (
    <div className="grid grid-cols-[7rem_minmax(0,1fr)] items-baseline gap-x-3">
      <dt className={label}>{title}</dt>
      <dd className="m-0 flex min-w-0 flex-wrap gap-x-3 gap-y-0.5 [overflow-wrap:anywhere]">
        {entries.slice(0, 2).map((entry) => (
          <span key={`${str(entry.src_file)}>${str(entry.dst_file)}`} className="font-mono" title={`${str(entry.src_file)} ${verb} ${str(entry.dst_file)}`}>
            {tail(str(entry.dst_file), 3)}
          </span>
        ))}
        {total !== null && total > Math.min(2, entries.length) ? <span className="text-faint">and {formatInt(total - Math.min(2, entries.length))} more</span> : null}
      </dd>
    </div>
  );
  return (
    <dl className="m-0 flex flex-col gap-0.5 text-xs">
      {added.length > 0 ? row("now imports", added, "imports", num(item.measures.added_count)) : null}
      {removed.length > 0 ? row("no longer imports", removed, "imported", num(item.measures.removed_count)) : null}
    </dl>
  );
}

function Code({ repo, item, pair, github, lines }: Pick<ShiftDetailsProps, "repo" | "item" | "pair" | "github" | "lines">) {
  const places = placesOf(item);
  if (lines.length === 0) return places.length > 0 ? <LocationList locations={places} github={github} commit={commitOf(item, pair)} max={2} /> : null;
  return (
    <ul className="m-0 flex w-full list-none flex-col gap-1.5 p-0 text-xs">
      {lines.slice(0, 2).map((line) => (
        <li key={line.id} className="flex min-w-0 flex-col gap-1">
          <span className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5 font-mono text-xs">
            {line.url ? (
              <a href={line.url} target="_blank" rel="noreferrer" title={`${line.path}: open the line on GitHub`}>
                {tail(line.path, 1)} {lineRange(line.start, line.end)}
              </a>
            ) : (
              <span>
                {tail(line.path, 1)} {lineRange(line.start, line.end)}
              </span>
            )}
            <NoteLink repo={repo} id={line.id} className="font-sans text-xs text-faint!" title="Open the code.span note with its trace">
              note
            </NoteLink>
          </span>
          <code className="block max-w-full overflow-x-auto rounded-md bg-code-bg px-2.5 py-1.5 font-mono text-xs whitespace-pre text-code-fg">{line.text.split("\n")[0]?.trim()}</code>
        </li>
      ))}
      {lines.length > 2 ? <li className="text-faint">and {lines.length - 2} more lines in the note of this item</li> : null}
    </ul>
  );
}

function Changes({ repo, github, changes }: { repo: string; github?: string; changes: readonly Note[] }) {
  if (changes.length === 0) return null;
  return (
    <ul className="m-0 flex list-none flex-col gap-0.5 p-0 text-xs" aria-label="Changes merged between the two snapshots in the modules of this item">
      {changes.slice(0, 2).map((change) => {
        const url = pullRequestUrl(github, change);
        return (
          <li key={change.id} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <NoteLink repo={repo} id={change.id} className="font-mono text-xs whitespace-nowrap" title="Open the change note with its trace">
              {sourceLabel(change)}
            </NoteLink>
            <span className="text-muted-foreground [overflow-wrap:anywhere]">{sourceTitle(change)}</span>
            {url ? (
              <a href={url} target="_blank" rel="noreferrer" className="whitespace-nowrap">
                on GitHub
              </a>
            ) : null}
          </li>
        );
      })}
      {changes.length > 2 ? <li className="text-faint">and {changes.length - 2} more linked changes, listed with the verdict</li> : null}
    </ul>
  );
}

/**
 * What the row leaves out, behind a closed fold.
 */
export function ShiftDetails({ repo, item, pair, github, lines, verdict, notes, causes }: ShiftDetailsProps) {
  const changes = linkedChanges(verdict, notes);
  const section = (title: string, body: ReactNode) => (
    <div className="flex min-w-0 flex-col gap-1">
      <span className={label}>{title}</span>
      {body}
    </div>
  );
  return (
    <Fold summary="Details" className="basis-full" contentClassName="mt-2 gap-2.5 border-l-2 border-border pl-3">
      <p className="text-[13px] text-foreground [overflow-wrap:anywhere]">{item.sentence}</p>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        {item.direction === "neutral" ? null : <DirectionMark direction={item.direction} />}
        <Magnitude value={item.magnitude} label="of the system" />
        {item.modules.length > 0 ? <ModuleList modules={item.modules} max={5} /> : null}
      </div>
      {item.type === "edge_targets" ? <Imports item={item} /> : null}
      {lines.length > 0 || placesOf(item).length > 0 ? section("Code", <Code repo={repo} item={item} pair={pair} github={github} lines={lines} />) : null}
      {causes && causes.length > 0 ? section("Introduced by, found with git blame on its import lines", <CauseList entries={causes} github={github} />) : null}
      {changes.length > 0 ? section("Merged in its modules between the two snapshots", <Changes repo={repo} github={github} changes={changes} />) : null}
      {verdict ? section("Verdict of the decision model", <VerdictCell repo={repo} verdict={verdict} notes={notes} />) : null}
    </Fold>
  );
}
