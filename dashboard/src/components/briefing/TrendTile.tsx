import { Segmented } from "@/components/Segmented";
import { statValue } from "@/components/Tiles";
import { cardTitle } from "@/components/type";
import { counted, joinClauses, seriesSummary } from "@/lib/chartSummary";
import type { Changepoint } from "@/lib/drift";
import { fullDay, MEASURES, monthLabel, type MeasureId, type MeasurePoint } from "@/lib/today";
import { cn } from "@/lib/utils";

import { BandLabels, Bands, BaselineTick, EndValue, restructuringBands } from "./TrendMarks";
import { formatCount } from "./words";

const DAY_MS = 86_400_000;

/** "27 Nov 2026: 789", the text of a point. The label of its snapshot is an internal name and not shown. */
const pointTitle = (point: MeasurePoint) => `${fullDay(point.date)}: ${formatCount(point.value)}`;

/** "Over 2 years" for the time between the first and the last snapshot. */
function spanTitle(from: number, to: number): string {
  const months = Math.round((to - from) / (30.44 * DAY_MS));
  if (months >= 18) return `Over ${Math.round(months / 12)} years`;
  return months >= 2 ? `Over ${months} months` : "Over time";
}

interface TrendTileProps {
  repo: string;
  series: Record<MeasureId, MeasurePoint[]>;
  measure: MeasureId;
  /** The address of this page with another measure. */
  hrefFor: (measure: MeasureId) => string;
  /** The restructurings: steps in which the module graph changed more than in other periods. */
  marks: readonly Changepoint[];
  className?: string;
}

/**
 * One repo measure at every snapshot, with true time on the x axis. The line and the grid stretch with the
 * box; the numbers and the dots are HTML on top, so they keep their size on a phone. Each restructuring is
 * a shaded band with a short label above the plot ("Restructuring, Feb to Mar 2025"; the full title on hover
 * and focus), the snapshot "t0" has a tick with its month, and the first and the last value stand at the two
 * ends of the line (TrendMarks.tsx). A text names a point by its day, never by the label of its snapshot.
 */
export function TrendTile({ repo, series, measure, hrefFor, marks, className }: TrendTileProps) {
  const chosen = MEASURES.find((entry) => entry.id === measure) ?? MEASURES[0];
  const points = series[chosen.id];
  const first = points[0];
  const last = points.at(-1);
  const from = first ? Date.parse(first.date) : Number.NaN;
  const to = last ? Date.parse(last.date) : Number.NaN;
  const drawable = points.length > 1 && Number.isFinite(from) && Number.isFinite(to) && to > from;

  const values = points.map((point) => point.value);
  let low = Math.min(...values);
  let high = Math.max(...values);
  if (low === high) {
    low -= 1;
    high += 1;
  }
  const x = (date: string) => ((Date.parse(date) - from) / (to - from)) * 100;
  const y = (value: number) => ((high - value) / (high - low)) * 100;
  // Every measure is a count, so the middle mark is a whole number. With a step of one it falls on the top mark.
  const ticks = [...new Set([high, Math.round((high + low) / 2), low])];
  const years: number[] = [];
  if (drawable) {
    for (let year = new Date(from).getUTCFullYear() + 1; Date.UTC(year, 0, 1) <= to; year += 1) years.push(year);
  }
  const bands = drawable ? restructuringBands(marks, from, to) : [];
  // The snapshot "t0" is the first comparison point of a repository. It gets a tick with its month.
  const baseline = drawable ? points.find((point) => point.label === "t0") : undefined;
  // An axis number next to the first value of the line would be printed into it.
  const axisTicks = first ? ticks.filter((tick) => Math.abs(y(tick) - y(first.value)) >= 12) : ticks;
  const daily = drawable ? points.filter((point) => point.relative && to - Date.parse(point.date) <= 15 * DAY_MS).length : 0;
  // What Checky reads of the line: its peak, its two ends, its low, and the shaded restructurings.
  const data = drawable
    ? joinClauses([
        seriesSummary(chosen.title, points.map((point) => ({ at: fullDay(point.date), value: point.value })), formatCount),
        bands.length > 0 ? `${counted(bands.length, "restructuring")} shaded: ${bands.map((band) => band.span).join(", ")}` : "",
      ])
    : "";

  return (
    <section data-checky-target="trend" className={cn("flex min-w-0 flex-col gap-3 rounded-lg bg-card px-5 py-4 shadow-card", className)}>
      <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="flex min-w-0 flex-col gap-0.5">
          <h2 className={cardTitle}>{drawable ? spanTitle(from, to) : "Over time"}</h2>
          <p className="text-sm text-muted-foreground">
            {chosen.title}
            {drawable ? ` at ${points.length} snapshots, ${monthLabel(first!.date)} to ${monthLabel(last!.date)}.` : ""}
            {daily > 1 ? ` The last ${daily} are daily.` : ""}
          </p>
        </div>
        {last ? (
          <p className={statValue}>
            {formatCount(last.value)}
            <span className="text-sm font-medium text-muted-foreground"> now</span>
          </p>
        ) : null}
      </header>

      {/* On a phone the four measures take two rows. A track of 32 px with a radius of 16 px is still a pill on one row and becomes a rounded box on two. */}
      <Segmented
        label="Measure"
        showLabel={false}
        className="[&>div]:rounded-2xl"
        options={MEASURES.map((entry) => ({ label: entry.label, href: hrefFor(entry.id), active: entry.id === chosen.id, title: entry.title }))}
      />

      {drawable ? (
        <>
          <BandLabels repo={repo} bands={bands} />
          <div className="relative h-44 sm:h-56" data-checky-data={data} role="img" aria-label={`${chosen.title}: ${formatCount(first!.value)} on ${fullDay(first!.date)}, ${formatCount(last!.value)} on ${fullDay(last!.date)}, lowest ${formatCount(Math.min(...values))}, highest ${formatCount(Math.max(...values))}`}>
            <div className="absolute inset-y-3 left-0 w-10 text-right text-[11px] text-faint tabular-nums" aria-hidden="true">
              {axisTicks.map((tick) => (
                <span key={tick} className="absolute right-0 -translate-y-1/2" style={{ top: `${y(tick)}%` }}>
                  {formatCount(Number(tick.toFixed(1)))}
                </span>
              ))}
              <EndValue end="start" top={y(first!.value)} text={formatCount(first!.value)} title={pointTitle(first!)} />
            </div>
            <div className="absolute inset-y-3 right-12 left-12">
              {ticks.map((tick) => (
                <span key={tick} className="absolute inset-x-0 border-t border-border" style={{ top: `${y(tick)}%` }} />
              ))}
              <Bands bands={bands} />
              {/* The line keeps its element when the measure changes, so it draws once, on load. */}
              <svg className="briefing-draw absolute inset-0 size-full overflow-visible" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
                <polyline
                  className="fill-none stroke-chart-1 [stroke-linecap:round] [stroke-linejoin:round] [stroke-width:2] [vector-effect:non-scaling-stroke]"
                  points={points.map((point) => `${x(point.date).toFixed(2)},${y(point.value).toFixed(2)}`).join(" ")}
                />
              </svg>
              {points.map((point, index) =>
                (point.key && !point.relative) || index === points.length - 1 ? (
                  <span
                    key={point.noteId}
                    className={cn(
                      "briefing-in absolute -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-chart-1",
                      index === points.length - 1 ? "size-2.5 bg-chart-1" : "size-2 bg-card",
                    )}
                    style={{ left: `${x(point.date)}%`, top: `${y(point.value)}%`, animationDelay: "700ms" }}
                    title={pointTitle(point)}
                  />
                ) : null,
              )}
              <EndValue end="end" top={y(last!.value)} text={formatCount(last!.value)} title={pointTitle(last!)} />
            </div>
          </div>
          <div className={cn("relative mx-12 text-[11px] text-faint tabular-nums", baseline ? "h-8" : "h-4")} aria-hidden="true">
            {years.map((year) => (
              <span key={year} className="absolute -translate-x-1/2" style={{ left: `${x(new Date(Date.UTC(year, 0, 1)).toISOString())}%` }}>
                {year}
              </span>
            ))}
            {baseline ? <BaselineTick left={x(baseline.date)} label={monthLabel(baseline.date)} title={`The earliest comparison: the commit of ${fullDay(baseline.date)}`} /> : null}
          </div>
          {bands.length > 0 ? (
            <p className="flex items-center gap-2 text-xs text-muted-foreground">
              <span className="inline-block size-3 shrink-0 border-x border-foreground/10 bg-foreground/[0.06]" aria-hidden="true" />
              <span>{bands.length === 1 ? "Shaded: a large restructuring of the module graph." : "Shaded: large restructurings of the module graph."}</span>
            </p>
          ) : null}
        </>
      ) : (
        <p className="text-muted-foreground">{points.length === 1 ? "One snapshot so far. A line needs two." : "This export holds no value of this measure."}</p>
      )}
    </section>
  );
}
