import type { ReactNode } from "react";

import { DataTable, type Column } from "@/components/DataTable";
import { Fold } from "@/components/Fold";
import { PairBars, PairBarsGroup } from "@/components/PairBars";
import { ToneBadge } from "@/components/views/ToneBadge";
import { fieldLabel } from "@/components/views/values";
import { COHORT_MEASURES, groupBars, groupSummary, SMALL_GROUP, type CohortMeasure } from "@/lib/cohort";
import { formatDate, formatInt } from "@/lib/format";
import { num, str, type Dict } from "@/lib/payload";
import { cn } from "@/lib/utils";

import { isShare, percent, show } from "./numbers";
import { FOLD_TABLE, PANEL_FOOT } from "./parts";

/** A group of changes after the cutoff, as cohort.ai writes it, with how the page names it. */
export interface CohortGroup {
  id: string;
  /** Over the size of the group, and in the legend of its bars. */
  title: string;
  /** Next to each of its bars, where the legend has named the group in full already: "With marker". */
  short?: string;
  /** Over its column of the table. */
  header: string;
  group: Dict;
  /** What `share` is a share of, after the percentage: "of those after the cutoff". */
  shareOf: string;
  /** What the group counts, after its size: "changes" or "merged pull requests". */
  unit?: string;
}

/** What the groups of a panel are made of: the measures name it in their labels and under each value. */
export interface Noun {
  singular: string;
  plural: string;
}

export const CHANGES: Noun = { singular: "change", plural: "changes" };
export const PULL_REQUESTS: Noun = { singular: "pull request", plural: "pull requests" };

const COHORT_KNOWN = new Set(["n", "share", "base", "first_change", "last_change", "rework_eligible", ...COHORT_MEASURES.map((measure) => measure.key)]);

/** The measures of some groups: the known ones first, then any other number under its field name. */
function cohortMeasures(groups: readonly CohortGroup[]): CohortMeasure[] {
  return [
    ...COHORT_MEASURES,
    ...[...new Set(groups.flatMap((entry) => Object.keys(entry.group)))]
      .filter((key) => !COHORT_KNOWN.has(key))
      .sort()
      .map((key) => ({ key, label: fieldLabel(key), hint: isShare(key) ? "share of the group" : "", share: isShare(key) })),
  ].filter((measure) => measure.key === "rework_share" || groups.some((entry) => num(entry.group[measure.key]) !== null));
}

/** One number of a group, with the size of the group next to it. */
function cohortCell(group: Dict, measure: CohortMeasure, noun: Noun): ReactNode {
  const value = num(group[measure.key]);
  const rework = measure.key === "rework_share";
  const n = num(rework ? group.rework_eligible : group.n);
  if (value === null && !rework) return <span className="text-faint">not measured</span>;
  let size = rework ? "eligible count not stated" : "group size not stated";
  if (n !== null) {
    const groupSize = `${formatInt(n)} ${rework ? `eligible ${noun.plural}` : noun.plural}`;
    if (value === null) size = groupSize;
    else if (measure.share) size = `${formatInt(Math.round(value * n))} of ${groupSize}`;
    else size = `of ${groupSize}`;
  }
  return (
    <span className="inline-flex flex-col items-end gap-px">
      {value === null ? (
        <span className="text-faint">not measured</span>
      ) : (
        <span className="font-semibold">{rework ? `${(value * 100).toFixed(1)}%` : measure.share ? percent(value) : show(value)}</span>
      )}
      <span className="font-sans text-xs whitespace-normal text-faint">{size}</span>
    </span>
  );
}

function cohortColumns(groups: readonly CohortGroup[], noun: Noun): Column<CohortMeasure>[] {
  return [
    {
      id: "measure",
      header: "Measure",
      cell: (measure) => (
        <span className="flex flex-col gap-0.5">
          <span>{measure.label}</span>
          {measure.hint ? <span className="text-xs text-faint">{measure.hint}</span> : null}
        </span>
      ),
    },
    ...groups.map((entry): Column<CohortMeasure> => ({ id: entry.id, header: entry.header, numeric: true, cell: (measure) => cohortCell(entry.group, measure, noun) })),
  ];
}

const smallBadge = (
  <ToneBadge tone="warn" className="text-xs">
    small group
  </ToneBadge>
);

function CohortHead({ title, group, shareOf, unit = "changes" }: CohortGroup) {
  const n = num(group.n);
  const share = num(group.share);
  const first = formatDate(str(group.first_change));
  const last = formatDate(str(group.last_change));
  return (
    <div className="flex flex-col gap-0.5 px-5 py-4 not-first:border-t sm:not-first:border-t-0 sm:not-first:border-l">
      <span className="text-[13px] text-muted-foreground">{title}</span>
      <span className="text-lg leading-snug font-semibold tabular-nums">{n !== null ? formatInt(n) : "?"}</span>
      <span className="text-xs text-muted-foreground">
        {unit}
        {share !== null ? `, ${percent(share)} ${shareOf}` : ""}
      </span>
      {first && last ? <span className="text-xs text-faint">{first === last ? first : `${first} to ${last}`}</span> : null}
      {n !== null && n < SMALL_GROUP ? <span className="mt-1">{smallBadge}</span> : null}
    </div>
  );
}

/** The measure labels of COHORT_MEASURES, said of another noun than "change". */
function measuresOf(measures: readonly CohortMeasure[], noun: Noun): CohortMeasure[] {
  if (noun === CHANGES) return [...measures];
  const capital = noun.plural.charAt(0).toUpperCase() + noun.plural.slice(1);
  return measures.map((measure) => ({
    ...measure,
    label: measure.label.replace(/^Changes\b/, capital).replace(/\bper change$/, `per ${noun.singular}`),
    hint: measure.hint.replace(/\bthe changes\b/, `the ${noun.plural}`),
  }));
}

/** The sizes of all groups side by side, then every measure of them as a table, unknown measures included. */
export function CohortTable({ groups, noun = CHANGES }: { groups: readonly CohortGroup[]; noun?: Noun }) {
  return (
    <div className="min-w-0">
      <div className={cn("grid border-b", groups.length === 3 ? "grid-cols-1 sm:grid-cols-3" : "grid-cols-1 sm:grid-cols-2")}>
        {groups.map((entry) => (
          <CohortHead key={entry.id} {...entry} />
        ))}
      </div>
      <DataTable columns={cohortColumns(groups, noun)} rows={measuresOf(cohortMeasures(groups), noun)} rowKey={(measure) => measure.key} empty="The report holds no group measures." />
    </div>
  );
}

const reworkBase = (group: Dict) => {
  const base = num(group.rework_eligible);
  return base !== null ? formatInt(base) : "?";
};

/**
 * One group against another, as paired bars per known measure. A group or a rework base under SMALL_GROUP
 * is drawn hollow: its shares move a lot with a few changes. The legend names both groups with their sizes,
 * so the lighter fill is never the only way to tell them apart.
 */
export function CohortBars({ main, compare, noun = CHANGES, className }: { main: CohortGroup; compare: CohortGroup; noun?: Noun; className?: string }) {
  const rows = groupBars(measuresOf(COHORT_MEASURES, noun), [
    { id: main.id, label: main.title, group: main.group },
    { id: compare.id, label: compare.title, group: compare.group },
  ]).filter((row) => row.key === "rework_share" || row.bars.some((bar) => bar.value !== null));
  if (rows.length === 0) return <p className="text-[13px] text-muted-foreground">The report holds no measure of these groups.</p>;
  const legend = [main, compare].map((entry, index) => {
    const n = num(entry.group.n);
    return (
      <span key={entry.id} className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
        <i aria-hidden="true" className={cn("block h-2 w-4 rounded-full", index === 0 ? "bg-chart-1" : "bg-chart-1/40")} />
        <span className="text-foreground">{entry.title}</span>
        <span className="tabular-nums">{n !== null ? `${formatInt(n)} ${entry.unit ?? noun.plural}` : "size not stated"}</span>
        {n === null || n < SMALL_GROUP ? smallBadge : null}
      </span>
    );
  });
  return (
    <div className={cn("flex min-w-0 flex-col gap-4", className)} data-checky-data={groupSummary(rows)}>
      <p className="flex flex-wrap gap-x-5 gap-y-1.5 text-xs text-muted-foreground">
        {legend}
        {rows.some((row) => row.bars.some((bar) => bar.small && bar.value !== null)) ? (
          <span className="inline-flex items-center gap-2">
            <i aria-hidden="true" className="block h-2 w-4 rounded-full border border-dashed border-chart-1 bg-chart-1/15" />
            fewer than {formatInt(SMALL_GROUP)} {noun.plural} behind the value
          </span>
        ) : null}
      </p>
      {/* Four measures in one row on a wide screen: the panel has the full width, and two rows of two would double its height. */}
      <PairBarsGroup className="gap-x-6 sm:grid-cols-2 xl:grid-cols-4">
        {rows.map((row) => (
          <PairBars
            key={row.key}
            label={row.label}
            // The legend gives each group's size; only rework counts a different base, so only its hint names it.
            hint={row.key === "rework_share" ? `${row.hint}, of ${reworkBase(main.group)} and ${reworkBase(compare.group)} eligible ${noun.plural}` : row.hint}
            max={row.max}
            summary={groupSummary([row])}
            inline
            bars={row.bars.map((bar, index) => ({ label: (index === 0 ? main.short : compare.short) ?? bar.label, value: bar.value, text: bar.text, tone: index === 0 ? "main" : "compare", hollow: bar.small }))}
          />
        ))}
      </PairBarsGroup>
    </div>
  );
}

interface MarkerFactsProps {
  marked: Dict;
  /** Changes after the cutoff, the base of the marked share. */
  after: number | null;
  month: string;
}

/**
 * How far the visible AI marker spread after the cutoff, as one line: share, first and latest marked change.
 * The count itself is the headline's figure and the legend's group size, so it is not said a third time here.
 */
export function MarkerFacts({ marked, after, month }: MarkerFactsProps) {
  const share = num(marked.share);
  const first = formatDate(str(marked.first_change));
  const last = formatDate(str(marked.last_change));
  if (share === null && !first) return null;
  return (
    <p className="m-0 flex flex-wrap items-baseline gap-x-5 gap-y-1 text-[13px] text-muted-foreground tabular-nums">
      {share !== null ? (
        <span>
          <span className="font-semibold text-foreground">{percent(share)}</span> of the {after !== null ? `${formatInt(after)} ` : ""}changes since {month} carry a marker
        </span>
      ) : null}
      {first ? (
        <span>
          First marked change <span className="text-foreground">{first}</span>
          {last && last !== first ? (
            <>
              , latest <span className="text-foreground">{last}</span>
            </>
          ) : null}
        </span>
      ) : null}
    </p>
  );
}

/** The review groups: paired bars first, the full table folded under them. */
export function Cohorts({ groups, noun = CHANGES, lead }: { groups: readonly [CohortGroup, CohortGroup]; noun?: Noun; lead?: ReactNode }) {
  return (
    <>
      {lead}
      <CohortBars main={groups[0]} compare={groups[1]} noun={noun} className="px-5 pt-4 pb-5" />
      <div className={PANEL_FOOT}>
        <Fold summary="All numbers as a table" className="basis-full" contentClassName={FOLD_TABLE}>
          <CohortTable groups={groups} noun={noun} />
        </Fold>
      </div>
    </>
  );
}
