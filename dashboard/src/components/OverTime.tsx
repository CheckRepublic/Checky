import { Fold } from "@/components/Fold";
import { NoteLink } from "@/components/NoteLink";
import { ReleaseLegend, ReleaseTicks } from "@/components/ReleaseTicks";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatNumber, niceTicks } from "@/components/views/values";
import { joinClauses, seriesSummary } from "@/lib/chartSummary";
import type { Changepoint, PairInfo, TrendPoint, TrendSeries } from "@/lib/drift";
import { formatDate } from "@/lib/format";
import { marksOnTime, releaseClause, releasesWithin, releaseSentence, type Release } from "@/lib/releaseMarks";
import { cn } from "@/lib/utils";

interface OverTimeProps {
  repo: string;
  series: readonly TrendSeries[];
  changepoints: readonly Changepoint[];
  /** The pair the page shows. Its two snapshots are marked on every chart. */
  pair?: PairInfo;
  /** An ISO date drawn as a dashed line labelled "cutoff", for a page that compares the time before and after it. */
  cutoff?: string;
  /**
   * Start every y axis at zero. Without it an axis whose low is 10 or more is cut to the data, which reads
   * well for a structure metric but makes a change of a few percent look like a steep climb.
   */
  zero?: boolean;
  /** The snapshot label the change in each caption is measured from. Default: the first snapshot of the series. */
  baseline?: string;
  /**
   * Columns of the chart grid, for a page that knows how many charts it draws. The charts scale with their
   * column, and their 11px labels with them, so a page picks columns of about SIZE.width. Default: as many 13rem charts as fit.
   */
  gridClassName?: string;
  /** Puts the legend into the chart grid as one more cell, with these classes, instead of a line under it. */
  legendCellClassName?: string;
  /** Also print the first value in each caption, next to the change: "+12% from 1,234 at 2024-10". */
  showFirst?: boolean;
  /** Releases of the repo, drawn as ticks on the time axis of every chart; none are drawn without them. */
  releases?: readonly Release[];
}

// Close to the width a chart gets on a wide screen, so the 11px labels render at about that size.
const SIZE = { width: 300, height: 170 };
const MARGIN = { top: 12, right: 14, bottom: 36, left: 44 };
const PLOT = { width: SIZE.width - MARGIN.left - MARGIN.right, height: SIZE.height - MARGIN.top - MARGIN.bottom };

/** 716214 gives "716k", 1463672 gives "1.46M". Small numbers stay as they are. */
export function compact(value: number): string {
  const abs = Math.abs(value);
  if (abs >= 1_000_000) return `${(value / 1_000_000).toFixed(abs >= 10_000_000 ? 1 : 2)}M`;
  if (abs >= 10_000) return `${Math.round(value / 1000)}k`;
  return formatNumber(value);
}

function relative(first: number, last: number): string {
  if (first === last) return "no change";
  if (first === 0) return `from 0 to ${formatNumber(last)}`;
  const percent = ((last - first) / Math.abs(first)) * 100;
  const rounded = Math.abs(percent) >= 10 ? percent.toFixed(0) : percent.toFixed(1);
  return `${percent > 0 ? "+" : ""}${rounded}%`;
}

interface Domain {
  min: number;
  max: number;
  years: number[];
}

function x(domain: Domain, time: number): number {
  return domain.max === domain.min ? MARGIN.left + PLOT.width / 2 : MARGIN.left + ((time - domain.min) / (domain.max - domain.min)) * PLOT.width;
}

/** "Mar 2025". A fixed locale and time zone, so the server and the browser write the same text. */
function monthYear(time: number): string {
  return new Date(time).toLocaleString("en-US", { month: "short", year: "numeric", timeZone: "UTC" });
}

interface ChartProps {
  series: TrendSeries;
  domain: Domain;
  changepoints: readonly Changepoint[];
  pair?: PairInfo;
  cutoff: number | null;
  zero: boolean;
  baseline?: string;
  showFirst: boolean;
  releases: readonly Release[];
}

function Chart({ series, domain, changepoints, pair, cutoff, zero, baseline, showFirst, releases }: ChartProps) {
  const values = series.points.map((point) => point.value);
  const low = Math.min(...values);
  const high = Math.max(...values);
  // A small count keeps the zero line, so one more cycle does not look like a jump.
  const ticks = niceTicks(zero || low < 10 ? Math.min(0, low) : low, high, 3);
  const yMin = ticks[0] ?? 0;
  const yMax = ticks.at(-1) ?? 1;
  const y = (value: number) => MARGIN.top + PLOT.height - ((value - yMin) / (yMax - yMin || 1)) * PLOT.height;
  const at = (point: TrendPoint) => ({ cx: x(domain, Date.parse(point.date)), cy: y(point.value) });
  const path = series.points.map((point, index) => `${index === 0 ? "M" : "L"}${at(point).cx.toFixed(1)},${at(point).cy.toFixed(1)}`).join(" ");
  const first = series.points[0];
  const last = series.points.at(-1);
  if (!first || !last) return null;
  const since = (baseline !== undefined ? series.points.find((point) => point.label === baseline) : undefined) ?? first;

  const marks = pair
    ? [pair.from, pair.to]
        .map((snapshot, index) => (snapshot ? { label: index === 0 ? pair.fromLabel : pair.toLabel, at: x(domain, Date.parse(snapshot.date)) } : null))
        .filter((mark) => mark !== null)
    : [];
  // Two snapshots a few commits apart share one label, or the two would be printed on top of each other.
  const close = marks.length === 2 && Math.abs((marks[1]?.at ?? 0) - (marks[0]?.at ?? 0)) < 56;
  const bottom = MARGIN.top + PLOT.height;
  const cutoffAt = cutoff !== null ? x(domain, cutoff) : null;
  const start = x(domain, Date.parse(first.date));
  const releaseMarks = marksOnTime(releases, domain.min, domain.max, (time) => x(domain, time));

  // What Checky reads of the line: its peak, its two ends, its low, and the changepoints in it.
  const data = joinClauses([
    seriesSummary(series.title, series.points.map((point) => ({ at: formatDate(point.date), value: point.value })), formatNumber),
    changepoints.length > 0 ? `${changepoints.length} ${changepoints.length === 1 ? "changepoint" : "changepoints"} shaded` : "",
    cutoff !== null ? `cutoff ${formatDate(new Date(cutoff).toISOString())}` : "",
    releaseClause(releaseMarks),
  ]);

  return (
    <figure className="m-0 flex min-w-0 flex-col gap-1" data-checky-data={data}>
      <figcaption className="flex flex-wrap items-baseline gap-x-2">
        <span className="basis-full text-[13px] text-muted-foreground">{series.title}</span>
        <span className="text-lg font-semibold text-foreground tabular-nums">{formatNumber(last.value)}</span>
        <span className="text-xs text-muted-foreground" title={`${formatNumber(since.value)} at ${since.label}, ${formatNumber(last.value)} at ${last.label}`}>
          {showFirst ? `${relative(since.value, last.value)} from ${formatNumber(since.value)} at ${since.label}` : `${relative(since.value, last.value)} since ${since.label}`}
        </span>
      </figcaption>
      <svg className="block h-auto w-full overflow-visible" viewBox={`0 0 ${SIZE.width} ${SIZE.height}`} role="img" aria-label={[`${series.title} at ${series.points.length} snapshots: ${formatNumber(first.value)} on ${formatDate(first.date)}, ${formatNumber(last.value)} on ${formatDate(last.date)}.`, releaseSentence(releaseMarks)].filter(Boolean).join(" ")}>
        {changepoints.map((point) => {
          const from = x(domain, Date.parse(point.windowFrom));
          const to = x(domain, Date.parse(point.windowTo));
          return (
            <rect key={point.note.id} className="fill-foreground/[0.06]" x={from} y={MARGIN.top} width={Math.max(3, to - from)} height={PLOT.height}>
              <title>{`Changepoint between ${point.labelFrom} and ${point.labelTo}`}</title>
            </rect>
          );
        })}
        {ticks.map((tick) => (
          <g key={tick}>
            <line className="stroke-border" x1={MARGIN.left} x2={SIZE.width - MARGIN.right} y1={y(tick)} y2={y(tick)} />
            <text className="fill-muted-foreground text-[11px] tabular-nums" x={MARGIN.left - 7} y={y(tick) + 3.5} textAnchor="end">
              {compact(tick)}
            </text>
          </g>
        ))}
        {domain.years.map((year) => {
          const at = x(domain, Date.UTC(year, 0, 1));
          return (
            <g key={year}>
              <line className="stroke-border-strong" x1={at} x2={at} y1={bottom} y2={bottom + 4} />
              <text className="fill-muted-foreground text-[11px] tabular-nums" x={at} y={bottom + 14} textAnchor="middle">
                {year}
              </text>
            </g>
          );
        })}
        {marks.map((mark, index) => (
          <line key={`${mark.label}:${index}`} className="stroke-faint [stroke-dasharray:3_3]" x1={mark.at} x2={mark.at} y1={MARGIN.top} y2={bottom + 16} />
        ))}
        {cutoffAt !== null ? (
          <g>
            <line className="stroke-faint [stroke-dasharray:3_3]" x1={cutoffAt} x2={cutoffAt} y1={MARGIN.top - 4} y2={bottom} />
            <text className="fill-muted-foreground text-[11px]" x={cutoffAt > SIZE.width - 44 ? cutoffAt - 4 : cutoffAt + 4} y={MARGIN.top - 4} textAnchor={cutoffAt > SIZE.width - 44 ? "end" : "start"}>
              cutoff
            </text>
          </g>
        ) : null}
        {/* Without a pair the row under the years is free. It names the first snapshot, because the years alone do not
            show that a series may start only a few months before the cutoff. */}
        {!pair ? (
          <text className="fill-muted-foreground text-[11px] tabular-nums" x={start} y={SIZE.height - 4} textAnchor={start > SIZE.width - 60 ? "end" : "start"}>
            {`from ${monthYear(Date.parse(first.date))}`}
          </text>
        ) : null}
        {!pair ? null : close ? (
          <text className="fill-foreground font-mono text-[11px] font-semibold" x={Math.min(SIZE.width - 4, ((marks[0]?.at ?? 0) + (marks[1]?.at ?? 0)) / 2)} y={SIZE.height - 4} textAnchor="middle">
            {pair.label}
          </text>
        ) : (
          marks.map((mark, index) => (
            <text key={`${mark.label}:${index}`} className="fill-foreground font-mono text-[11px] font-semibold" x={mark.at} y={SIZE.height - 4} textAnchor={mark.at > SIZE.width - 40 ? "end" : mark.at < MARGIN.left + 12 ? "start" : "middle"}>
              {mark.label}
            </text>
          ))
        )}
        <ReleaseTicks marks={releaseMarks} base={bottom} height={5} />
        {series.points.length > 1 ? <path className="fill-none stroke-chart-1 [stroke-linecap:round] [stroke-linejoin:round] [stroke-width:2]" d={path} /> : null}
        {series.points.map((point) => (
          <circle key={point.noteId} className={point.key ? "fill-chart-1 stroke-card [stroke-width:2]" : "fill-chart-1"} {...at(point)} r={point.key ? 4 : 2.5} />
        ))}
        {series.points.map((point) => (
          <circle key={`hit:${point.noteId}`} className="fill-transparent hover:fill-chart-1/20" {...at(point)} r={9}>
            <title>{`${point.label} (${formatDate(point.date)}): ${formatNumber(point.value)}`}</title>
          </circle>
        ))}
      </svg>
    </figure>
  );
}

/**
 * The repo metrics at every snapshot, light quarterly ones included: one small chart per metric
 * on a shared time axis. Changepoints are drawn as bands, the snapshots of the pair and a cutoff as dashed lines.
 */
export function OverTime({ repo, series, changepoints, pair, cutoff, zero = false, baseline, gridClassName, legendCellClassName, showFirst = false, releases = [] }: OverTimeProps) {
  const times = series.flatMap((entry) => entry.points.map((point) => Date.parse(point.date))).filter((time) => !Number.isNaN(time));
  if (times.length === 0) return <p className="text-sm text-muted-foreground">The export holds no repo metric per snapshot, so there is no history to draw.</p>;
  const cutoffTime = cutoff !== undefined && !Number.isNaN(Date.parse(cutoff)) ? Date.parse(cutoff) : null;
  // The cutoff widens the axis when it falls outside the snapshots, so "no snapshot before the cutoff" stays visible.
  const bounds = cutoffTime !== null ? [...times, cutoffTime] : times;
  const min = Math.min(...bounds);
  const max = Math.max(...bounds);
  const years: number[] = [];
  for (let year = new Date(min).getUTCFullYear() + 1; Date.UTC(year, 0, 1) <= max; year++) years.push(year);
  const domain: Domain = { min, max, years };

  const snapshots = series[0]?.points ?? [];
  const value = (entry: TrendSeries, label: string) => entry.points.find((point) => point.label === label);

  const legend = (
    <p
      className={cn(
        "flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted-foreground [&>span]:inline-flex [&>span]:items-center [&>span]:gap-2",
        legendCellClassName && cn("m-0 content-start", legendCellClassName),
      )}
    >
      <span>
        <i className="block size-2 rounded-full bg-chart-1" />
        full snapshot
      </span>
      <span>
        <i className="mx-0.5 block size-1.5 rounded-full bg-chart-1" />
        quarterly, metrics only
      </span>
      {changepoints.length > 0 ? (
        <span>
          <i className="block size-2.5 border-x border-foreground/10 bg-foreground/[0.06]" />
          changepoint
        </span>
      ) : null}
      {pair ? (
        <span>
          <i className="mx-1 block h-3 w-0 border-l border-dashed border-faint" />
          {pair.label}
        </span>
      ) : null}
      {cutoffTime !== null ? (
        <span>
          <i className="mx-1 block h-3 w-0 border-l border-dashed border-faint" />
          cutoff, {formatDate(cutoff)}
        </span>
      ) : null}
      <ReleaseLegend releases={releasesWithin(releases, min, max)} />
      {!pair && snapshots[0] ? (
        <span>
          {snapshots.length} snapshots from {formatDate(snapshots[0].date)}
        </span>
      ) : null}
    </p>
  );

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <div className={cn("grid grid-cols-[repeat(auto-fill,minmax(min(100%,13rem),1fr))] gap-x-6 gap-y-5", gridClassName)}>
        {series.map((entry) => (
          <Chart key={entry.metric} series={entry} domain={domain} changepoints={changepoints} pair={pair} cutoff={cutoffTime} zero={zero} baseline={baseline} showFirst={showFirst} releases={releases} />
        ))}
        {legendCellClassName ? legend : null}
      </div>
      {legendCellClassName ? null : legend}
      <Fold summary="Show the data" count={snapshots.length} className="text-[13px]" contentClassName="mt-2">
        <Table className="text-[13px]">
          <TableHeader>
            <TableRow>
              <TableHead scope="col" className="pl-0">
                Snapshot
              </TableHead>
              <TableHead scope="col">Date</TableHead>
              {series.map((entry) => (
                <TableHead key={entry.metric} scope="col" className="text-right last:pr-0">
                  {entry.title}
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {snapshots.map((snapshot) => (
              <TableRow key={snapshot.label}>
                <TableCell className="pl-0 font-mono">{snapshot.label}</TableCell>
                <TableCell className="tabular-nums">{formatDate(snapshot.date)}</TableCell>
                {series.map((entry) => {
                  const point = value(entry, snapshot.label);
                  return (
                    <TableCell key={entry.metric} className="text-right tabular-nums last:pr-0">
                      {point ? (
                        <NoteLink repo={repo} id={point.noteId} title="Open the metric note with its trace">
                          {formatNumber(point.value)}
                        </NoteLink>
                      ) : (
                        <span className="text-faint">none</span>
                      )}
                    </TableCell>
                  );
                })}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Fold>
    </div>
  );
}
