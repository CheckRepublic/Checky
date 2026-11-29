import { AppLink } from "@/components/AppLink";
import { DataTable, type Column } from "@/components/DataTable";
import { DirectionMark, LocationList, Magnitude, ModuleList } from "@/components/DriftMarks";
import { NoteLink } from "@/components/NoteLink";
import { VerdictCell } from "@/components/VerdictCell";
import { ToneBadge } from "@/components/views/ToneBadge";
import { DRIFT_GROUPS, shownCount, type DriftItem, type PairInfo, type Verdict } from "@/lib/drift";
import type { DriftCauses } from "@/lib/driftCause";
import { formatInt } from "@/lib/format";
import type { Note } from "@/lib/types";

import type { ChangeGroup } from "./ChangeGroups";
import { CauseCoverage, IntroducedBy } from "./IntroducedBy";
import { commitOf, driftHref, placesOf, stepClass, stepName, linkSmall, measureClass, measureLine, titleLink, type DriftState } from "./shared";

/** Rows of a group before the reader asks for all. */
const GROUP_ROWS = 6;

interface GroupsInput {
  state: DriftState;
  pair: PairInfo;
  github?: string;
  items: readonly DriftItem[];
  /** All differences of the given types, also the ones without detail in the export. */
  count: (...types: string[]) => number;
  verdicts: ReadonlyMap<string, Verdict>;
  notes: ReadonlyMap<string, Note>;
  /** In a range of summed steps: the step of each item, by note frame. */
  stepNames?: ReadonlyMap<string, string>;
  /** The changes behind the differences, from the drift.cause note of the pair. */
  causes?: DriftCauses | null;
}

/** Every difference of the pair, one accordion group per kind with a table of its items. Kinds without a difference are left out. */
export function changeGroups({ state, pair, github, items, count, verdicts, notes, stepNames, causes }: GroupsInput): ChangeGroup[] {
  const columns: Column<DriftItem>[] = [
    {
      id: "title",
      header: "Change",
      headerClassName: "w-[32%]",
      cell: (item) => (
        <span className="flex min-w-0 flex-col items-start gap-0.5">
          <NoteLink repo={state.repo} id={item.note.id} className={titleLink} title={item.note.summary}>
            {item.title}
          </NoteLink>
          {measureLine(item) ? <span className={measureClass}>{measureLine(item)}</span> : null}
          {stepName(item, stepNames) ? <span className={stepClass}>in {stepName(item, stepNames)}</span> : null}
          <IntroducedBy entries={causes?.items.get(item.note.id)} github={github} />
        </span>
      ),
    },
    { id: "direction", header: "Direction", headerClassName: "w-[9%]", nowrap: true, cell: (item) => <DirectionMark direction={item.direction} /> },
    { id: "magnitude", header: "Share", headerClassName: "w-[11%]", nowrap: true, cell: (item) => <Magnitude value={item.magnitude} /> },
    { id: "modules", header: "Modules", headerClassName: "w-[15%]", cell: (item) => <ModuleList modules={item.modules} max={4} /> },
    {
      id: "verdict",
      header: "Verdict",
      headerClassName: "w-[16%]",
      // The decision model classifies only the largest items, so "not classified" on every other row would be noise.
      cell: (item) => (verdicts.has(item.note.id) ? <VerdictCell repo={state.repo} verdict={verdicts.get(item.note.id)} notes={notes} compact /> : null),
    },
    { id: "code", header: "Code", headerClassName: "w-[17%]", cell: (item) => <LocationList locations={placesOf(item)} github={github} commit={commitOf(item, pair)} max={1} /> },
  ];

  return DRIFT_GROUPS.flatMap((group) => {
    const all = items.filter((item) => group.types.includes(item.type));
    const total = count(...group.types);
    if (total === 0) return [];
    const expanded = state.show === group.id;
    const rows = expanded ? all : all.slice(0, GROUP_ROWS);
    const worse = all.filter((item) => item.direction === "worse").length;
    const better = all.filter((item) => item.direction === "better").length;
    const coverage = shownCount(rows.length, total);
    return [
      {
        id: group.id,
        title: group.title,
        summary: (
          <>
            {worse > 0 ? <ToneBadge tone="red">{worse} worse</ToneBadge> : null}
            {better > 0 ? <ToneBadge tone="green">{better} better</ToneBadge> : null}
            <span className="min-w-8 text-right text-muted-foreground tabular-nums">{formatInt(total)}</span>
          </>
        ),
        content: (
          <>
            <CauseCoverage causes={causes} items={all} />
            <DataTable columns={columns} rows={rows} rowKey={(item) => item.note.id} className="min-w-[940px] table-fixed" />
            {coverage || all.length > GROUP_ROWS ? (
              <p className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-5 pt-3 text-xs text-muted-foreground">
                <span>{coverage}</span>
                {all.length > GROUP_ROWS ? (
                  <AppLink href={driftHref(state, { show: expanded ? "" : group.id }, group.id)} scroll={false} className={linkSmall}>
                    {expanded ? `Show the ${GROUP_ROWS} largest only` : `Show ${formatInt(all.length)} exported items`}
                  </AppLink>
                ) : null}
              </p>
            ) : null}
          </>
        ),
      },
    ];
  });
}
