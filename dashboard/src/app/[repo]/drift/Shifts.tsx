import { ArrowRightLeftIcon, MinusIcon, PlusIcon } from "lucide-react";

import { Chip } from "@/components/Chip";
import { NoteLink } from "@/components/NoteLink";
import { compact } from "@/components/OverTime";
import { formatNumber } from "@/components/views/values";
import { joinClauses } from "@/lib/chartSummary";
import type { CodeLine, DriftItem, PairInfo, Verdict } from "@/lib/drift";
import type { DriftCauses } from "@/lib/driftCause";
import { num } from "@/lib/payload";
import type { Note } from "@/lib/types";

import { ShiftDetails } from "./ShiftDetails";
import { DIRECTION_READING, UNCLEAR, VERDICT_READING, measureLine, stepClass, stepName } from "./shared";

interface ShiftsProps {
  repo: string;
  /** The largest items of the pair, in the order to show. */
  items: readonly DriftItem[];
  verdicts: ReadonlyMap<string, Verdict>;
  pair: PairInfo;
  github?: string;
  /** Code lines per item id, for the details. */
  code: ReadonlyMap<string, readonly CodeLine[]>;
  notes: ReadonlyMap<string, Note>;
  /** In a range of summed steps: the step of each item, by note frame. */
  stepNames?: ReadonlyMap<string, string>;
  /** The changes behind the differences, from the drift.cause note of the pair. */
  causes?: DriftCauses | null;
}

/** Item types whose measures hold a value at both snapshots, and what that value counts. */
const SLOPE: Record<string, { before: string; after: string; unit: (item: DriftItem) => string }> = {
  metric_delta: {
    before: "before",
    after: "after",
    // The title names the metric and its module already.
    unit: () => "",
  },
  edge_weight: { before: "weight_before", after: "weight_after", unit: () => "references" },
  edge_targets: { before: "weight_before", after: "weight_after", unit: () => "references" },
  hotspot_emerging: {
    before: "before",
    after: "after",
    unit: (item) => {
      const commits = num(item.measures.commits_after);
      return commits === null ? "hotspot value" : `hotspot value, ${formatNumber(commits)} ${commits === 1 ? "commit" : "commits"} in the last year`;
    },
  },
};

/** Something that exists at one snapshot only: drawn as a mark, since it has no line from before to after. */
const ADDED = new Set(["new_usage", "api_added", "cycle_added", "cycle_merged"]);
const REMOVED = new Set(["edge_removed", "api_removed", "cycle_removed", "cycle_split"]);

const SLOPE_W = 150;
const SLOPE_H = 40;
const X1 = 42;
const X2 = 108;

function Slope({ before, after }: { before: number; after: number }) {
  const low = Math.min(0, before, after);
  const high = Math.max(before, after);
  // Zero based, so the steepness reads as the size of the change against the value itself.
  const y = (value: number) => SLOPE_H - 6 - (high === low ? 0 : ((value - low) / (high - low)) * (SLOPE_H - 12));
  const change = before === after ? "no change" : before === 0 ? "from none" : `${after > before ? "+" : ""}${Math.round(((after - before) / Math.abs(before)) * 100)}%`;
  return (
    <svg className="block h-auto w-[130px] shrink-0 overflow-visible sm:w-[150px]" viewBox={`0 0 ${SLOPE_W} ${SLOPE_H}`} role="img" aria-label={`${formatNumber(before)} before, ${formatNumber(after)} now (${change})`}>
      <line className="stroke-chart-1 [stroke-width:2]" x1={X1} x2={X2} y1={y(before)} y2={y(after)} />
      <circle className="fill-chart-1" cx={X1} cy={y(before)} r={3.5} />
      <circle className="fill-chart-1" cx={X2} cy={y(after)} r={3.5} />
      <text className="fill-muted-foreground text-[13px] tabular-nums" x={X1 - 7} y={y(before) + 4.5} textAnchor="end">
        {compact(before)}
      </text>
      <text className="fill-foreground text-[13px] font-semibold tabular-nums" x={X2 + 7} y={y(after) + 4.5} textAnchor="start">
        {compact(after)}
      </text>
    </svg>
  );
}

function Mark({ item }: { item: DriftItem }) {
  const kind = ADDED.has(item.type) ? "new" : REMOVED.has(item.type) ? "gone" : "changed";
  const Icon = kind === "new" ? PlusIcon : kind === "gone" ? MinusIcon : ArrowRightLeftIcon;
  return (
    <span className="flex h-10 w-[130px] shrink-0 items-center gap-2 pl-7 text-[13px] text-muted-foreground sm:w-[150px] sm:pl-8">
      <span className="grid size-5 place-items-center rounded-full bg-muted text-foreground shadow-[inset_0_0_0_1px_var(--border)]">
        <Icon className="size-3" strokeWidth={2.5} aria-hidden="true" />
      </span>
      {kind === "new" ? "new" : kind === "gone" ? "removed" : "changed"}
    </span>
  );
}

/** The largest changes of the pair, one row each. */
export function Shifts({ repo, items, verdicts, pair, github, code, notes, stepNames, causes }: ShiftsProps) {
  // What Checky reads of the slopes: the largest step against its own value first, then how the rows read.
  const steps = items.flatMap((item) => {
    const slope = SLOPE[item.type];
    const before = slope ? num(item.measures[slope.before]) : null;
    const after = slope ? num(item.measures[slope.after]) : null;
    return before !== null && after !== null ? [{ item, before, after, size: before === 0 ? Math.abs(after) : Math.abs((after - before) / before) }] : [];
  });
  const largest = [...steps].sort((a, b) => b.size - a.size)[0];
  const readings = new Map<string, number>();
  for (const item of items) {
    const verdict = verdicts.get(item.note.id);
    const label = (verdict ? (VERDICT_READING[verdict.verdict] ?? UNCLEAR) : DIRECTION_READING[item.direction]).label;
    readings.set(label, (readings.get(label) ?? 0) + 1);
  }
  const data = joinClauses([
    // A title often names the two values already ("0.22 to 0.81").
    largest ? `largest step: ${largest.item.title}${largest.item.title.includes(formatNumber(largest.after)) ? "" : `, ${formatNumber(largest.before)} before, ${formatNumber(largest.after)} now`}` : "",
    `${items.length} shifts: ${[...readings].map(([label, count]) => `${count} ${label}`).join(", ")}`,
    `${items.filter((item) => ADDED.has(item.type)).length} new, ${items.filter((item) => REMOVED.has(item.type)).length} removed`,
  ]);
  return (
    <ul className="m-0 flex list-none flex-col divide-y divide-border p-0" data-checky-data={data}>
      {items.map((item) => {
        const slope = SLOPE[item.type];
        const before = slope ? num(item.measures[slope.before]) : null;
        const after = slope ? num(item.measures[slope.after]) : null;
        const verdict = verdicts.get(item.note.id);
        const reading = verdict ? (VERDICT_READING[verdict.verdict] ?? UNCLEAR) : DIRECTION_READING[item.direction];
        const unit = slope && before !== null && after !== null ? slope.unit(item) : measureLine(item);
        return (
          <li key={item.note.id} className="flex flex-col gap-1 py-3 first:pt-0 last:pb-0">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
              <span className="flex min-w-0 flex-[1_1_13rem] flex-col gap-0.5">
                <span className="text-[13px] leading-snug font-semibold text-foreground [overflow-wrap:anywhere]">{item.title}</span>
                {unit ? <span className="text-xs text-muted-foreground [overflow-wrap:anywhere]">{unit}</span> : null}
                {stepName(item, stepNames) ? <span className={stepClass}>in {stepName(item, stepNames)}</span> : null}
              </span>
              {/* One unit that never wraps inside, so the slopes stay in one column on a phone too. */}
              <span className="flex shrink-0 items-center gap-3 sm:gap-4">
                {before !== null && after !== null ? <Slope before={before} after={after} /> : <Mark item={item} />}
                <span className="flex shrink-0 sm:w-28 sm:justify-center">
                  <Chip tone={reading.tone} title={verdict ? "What the decision model read from the changes and the decisions" : "Direction of the measurement; the decision model did not review this one"}>
                    {reading.label}
                  </Chip>
                </span>
                <NoteLink repo={repo} id={item.note.id} className="shrink-0 text-[13px]" title={item.sentence}>
                  Evidence<span className="sr-only">: {item.title}</span>
                </NoteLink>
              </span>
            </div>
            <ShiftDetails repo={repo} item={item} pair={pair} github={github} lines={code.get(item.note.id) ?? []} verdict={verdict} notes={notes} causes={causes?.items.get(item.note.id)} />
          </li>
        );
      })}
    </ul>
  );
}
