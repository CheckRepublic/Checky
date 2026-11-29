import { deltaText, isLevel, periodRibbon, valueText, type Shift } from "@/lib/cohort";
import { formatDate, formatInt } from "@/lib/format";
import { fullDay, monthLabel } from "@/lib/today";
import { cn } from "@/lib/utils";

import { percent, plural } from "./numbers";

interface HeadlineProps {
  /** "March 2025". */
  month: string;
  /** The measures of the two periods. Empty when the periods are not compared: `sentence` then says why. */
  shifts: readonly Shift[];
  /** The headline of lib/cohort: shown when there are no figures, and what Checky reads either way. */
  sentence: string;
  marker: string;
  marked: { n: number | null; share: number | null };
  changes: { before: number | null; after: number | null };
  windowFrom: string;
  cutoff: string;
  windowTo: string;
  firstMarked: string;
  /** Number of caveats the report states. */
  limits: number;
}

/** "26 months", "1 day": a period of a few days, as in a young repository, still reads. */
function lengthOf(months: number | null): string {
  if (months === null) return "length not known";
  if (months >= 1) return plural(Math.round(months), "month", "months");
  const days = Math.round(months * 30.44);
  return days >= 1 ? plural(days, "day", "days") : "under a day";
}

/** The measures in the words of a reader who has not seen the report. */
const PLAIN: Record<string, string> = {
  changes_per_month: "Changes merged per month",
  median_files_per_change: "Files touched by a typical change",
  share_multi_module: "Changes that reach across several modules",
};

interface Stat {
  id: string;
  figure: string;
  label: string;
  detail: string;
}

function statOf(shift: Shift): Stat | null {
  if (shift.before === null || shift.after === null) return null;
  const from = valueText(shift, shift.before);
  const to = valueText(shift, shift.after);
  const label = PLAIN[shift.id] ?? shift.label;
  // A median of a few files has no meaningful percent, so its two values are the figure themselves.
  if (shift.kind === "absolute") return { id: shift.id, figure: `${from} → ${to}`, label, detail: isLevel(shift) ? "the median, about level" : "the median before and since" };
  return { id: shift.id, figure: isLevel(shift) ? "about level" : deltaText(shift), label, detail: `from ${from} before to ${to} since` };
}

const FIGURE = "row-span-3 grid min-w-0 grid-rows-subgrid gap-y-0.5 border-l-2 border-chart-1/30 pl-3.5";
const FIGURE_VALUE = "m-0 text-[26px] leading-tight font-semibold whitespace-nowrap text-chart-1 tabular-nums sm:text-[28px]";

/** A label pinned to a point of the strip: it grows to the right of the point in the left half and to the left in the right half, so it never leaves the card. */
function pin(fraction: number): { style: { left: string }; className: string } {
  return { style: { left: `${(fraction * 100).toFixed(2)}%` }, className: fraction > 0.5 ? "-translate-x-full pr-1.5 text-right" : "pl-1.5" };
}

/**
 * The lead of the page: one large figure per measure that the two periods are compared on, the count of
 * changes with a visible AI marker, and a time strip with its marks named on the strip itself. The strip
 * matters because the periods differ in length, which is why the figures are rates, medians and shares.
 */
export function Headline({ month, shifts, sentence, marker, marked, changes, windowFrom, cutoff, windowTo, firstMarked, limits }: HeadlineProps) {
  const ribbon = periodRibbon({ windowFrom, cutoff, windowTo, firstMarked });
  const at = ribbon.cutoff;
  const stats = shifts.map(statOf).filter((stat): stat is Stat => stat !== null);
  const sizeOf = (count: number | null) => (count !== null ? ` · ${plural(count, "change", "changes")}` : "");
  const before = `${lengthOf(ribbon.beforeMonths)}${sizeOf(changes.before)}`;
  const after = `${lengthOf(ribbon.afterMonths)}${sizeOf(changes.after)}`;
  const firstAt = ribbon.firstMarked;

  return (
    <section aria-label={`What changed since ${month}`} data-checky-data={`${sentence} ${marker}`} className="flex min-w-0 flex-col gap-6 rounded-lg bg-card px-5 pt-4 pb-5 shadow-card">
      <div className="flex flex-col gap-4">
        <h2 className="text-lg leading-snug font-semibold text-foreground">What changed since {month}</h2>
        {stats.length > 0 ? null : <p className="max-w-[86ch] text-base leading-snug text-pretty text-muted-foreground">{sentence}</p>}
        {/* Each figure spans three rows of the list's grid, so a label that wraps to two lines does not push the
            detail of its figure below those of the figures beside it. */}
        <dl className="m-0 grid grid-cols-[repeat(auto-fit,minmax(min(100%,13rem),1fr))] gap-x-8 gap-y-5">
          {stats.map((stat) => (
            <div key={stat.id} className={FIGURE}>
              <dd className={FIGURE_VALUE}>{stat.figure}</dd>
              <dt className="text-sm leading-snug font-medium text-foreground">{stat.label}</dt>
              <dd className="m-0 text-xs text-muted-foreground tabular-nums">{stat.detail}</dd>
            </div>
          ))}
          {marked.n !== null ? (
            <div className={FIGURE}>
              <dd className={FIGURE_VALUE}>{formatInt(marked.n)}</dd>
              <dt className="text-sm leading-snug font-medium text-foreground">Changes with a visible AI marker</dt>
              <dd className="m-0 text-xs text-muted-foreground tabular-nums" title="A lower bound: many changes made with an AI tool carry no marker.">
                {marked.share !== null ? `${percent(marked.share)} of the changes since, ` : ""}a lower bound
              </dd>
            </div>
          ) : null}
        </dl>
      </div>

      {at !== null ? (
        <figure
          className="m-0 flex min-w-0 flex-col gap-1.5"
          role="img"
          aria-label={`Before: ${before}, ${formatDate(windowFrom)} to ${formatDate(cutoff)}. Since: ${after}, to ${formatDate(windowTo)}.${firstMarked ? ` First change with a visible AI marker on ${formatDate(firstMarked)}.` : ""}`}
        >
          <figcaption className="text-[13px] font-medium text-foreground">The two periods that are compared</figcaption>
          {/* The marks are named at their place on the strip. On a phone a pinned label has no room, so the same texts follow as lines below. */}
          <div className="relative hidden h-5 sm:block">
            <span className={cn("absolute bottom-0 text-xs whitespace-nowrap text-foreground", pin(at).className)} style={pin(at).style}>
              <span className="font-medium">Cutoff</span> · {fullDay(cutoff)}
            </span>
          </div>
          <div className="relative">
            <div className="flex h-12 overflow-hidden rounded-md">
              <span className="flex min-w-0 flex-col justify-center bg-chart-1/12 px-3" style={{ width: `${(at * 100).toFixed(2)}%` }}>
                {at >= 0.2 ? (
                  <>
                    <span className="truncate text-[13px] font-semibold text-foreground">Before</span>
                    <span className="truncate text-xs max-sm:hidden text-muted-foreground tabular-nums">{before}</span>
                  </>
                ) : null}
              </span>
              <span className="flex min-w-0 flex-1 flex-col justify-center bg-chart-1/30 px-3">
                {1 - at >= 0.2 ? (
                  <>
                    <span className="truncate text-[13px] font-semibold text-foreground">
                      Since<span className="max-sm:hidden"> {month}</span>
                    </span>
                    <span className="truncate text-xs max-sm:hidden text-muted-foreground tabular-nums">{after}</span>
                  </>
                ) : null}
              </span>
            </div>
            <span aria-hidden="true" className="absolute -top-1.5 -bottom-1.5 w-0.5 -translate-x-1/2 rounded-full bg-foreground" style={{ left: `${(at * 100).toFixed(2)}%` }} />
            {/* Only below the strip: across it the tick would run through the text of the period when the first marker follows the cutoff closely. */}
            {firstAt !== null ? <span aria-hidden="true" className="absolute top-[calc(100%-0.375rem)] h-3 w-0.5 -translate-x-1/2 rounded-full bg-chart-1" style={{ left: `${(firstAt * 100).toFixed(2)}%` }} /> : null}
          </div>
          {firstAt !== null ? (
            <div className="relative hidden h-5 sm:block">
              <span className={cn("absolute top-0 text-xs whitespace-nowrap text-chart-1", pin(firstAt).className)} style={pin(firstAt).style}>
                <span className="font-medium">First change with a visible AI marker</span> · {fullDay(firstMarked)}
              </span>
            </div>
          ) : null}
          <div className="flex justify-between gap-3 text-xs text-faint tabular-nums">
            <span>{monthLabel(windowFrom)}</span>
            <span>{monthLabel(windowTo)}</span>
          </div>
          {/* A phone has no room for the lengths inside the strip, so they lead the list of marks. */}
          <ul className="m-0 flex list-none flex-col gap-0.5 p-0 text-xs text-muted-foreground sm:hidden">
            <li>
              <span className="font-medium text-foreground">Before</span> · {before}
            </li>
            <li>
              <span className="font-medium text-foreground">Since {month}</span> · {after}
            </li>
            <li>
              <span className="font-medium text-foreground">Cutoff (solid line)</span> · {fullDay(cutoff)}
            </li>
            {firstAt !== null ? (
              <li>
                <span className="font-medium text-chart-1">First change with a visible AI marker (short mark below the strip)</span> · {fullDay(firstMarked)}
              </li>
            ) : null}
          </ul>
        </figure>
      ) : null}

      <p className="border-t border-dashed border-border pt-2.5 text-xs text-muted-foreground">
        Observed differences, not causes ·{" "}
        <a href="#caveats">{limits > 0 ? plural(limits, "limit", "limits") : "limits"} of this comparison</a>
      </p>
    </section>
  );
}
