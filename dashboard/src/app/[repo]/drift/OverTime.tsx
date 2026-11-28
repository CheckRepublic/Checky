import { Fold } from "@/components/Fold";
import { NoteLink } from "@/components/NoteLink";
import { formatNumber, niceTicks } from "@/components/views/values";
import { joinClauses, seriesSummary } from "@/lib/chartSummary";
import type { Changepoint, PairInfo, TrendPoint, TrendSeries } from "@/lib/drift";
import { formatDate } from "@/lib/format";


interface OverTimeProps {
  repo: string;
  series: readonly TrendSeries[];
  changepoints: readonly Changepoint[];
  /** The pair the page shows. Its two snapshots are marked on every chart. */
  pair: PairInfo;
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

function Chart({ series, domain, changepoints, pair }: { series: TrendSeries; domain: Domain; changepoints: readonly Changepoint[]; pair: PairInfo }) {
  const values = series.points.map((point) => point.value);
  const low = Math.min(...values);
  const high = Math.max(...values);
  // A small count keeps the zero line, so one more cycle does not look like a jump.
  const ticks = niceTicks(low < 10 ? Math.min(0, low) : low, high, 3);
  const yMin = ticks[0] ?? 0;
  const yMax = ticks.at(-1) ?? 1;
  const y = (value: number) => MARGIN.top + PLOT.height - ((value - yMin) / (yMax - yMin || 1)) * PLOT.height;
  const at = (point: TrendPoint) => ({ cx: x(domain, Date.parse(point.date)), cy: y(point.value) });
  const path = series.points.map((point, index) => `${index === 0 ? "M" : "L"}${at(point).cx.toFixed(1)},${at(point).cy.toFixed(1)}`).join(" ");
  const first = series.points[0];
  const last = series.points.at(-1);
  if (!first || !last) return null;

  const marks = [pair.from, pair.to]
    .map((snapshot, index) => (snapshot ? { label: index === 0 ? pair.fromLabel : pair.toLabel, at: x(domain, Date.parse(snapshot.date)) } : null))
    .filter((mark) => mark !== null);
  // Two snapshots a few commits apart share one label, or the two would be printed on top of each other.
  const close = marks.length === 2 && Math.abs((marks[1]?.at ?? 0) - (marks[0]?.at ?? 0)) < 56;
  const bottom = MARGIN.top + PLOT.height;

  // What Checky reads of the line: its peak, its two ends, its low, and the changepoints in it.
  const data = joinClauses([
    seriesSummary(series.title, series.points.map((point) => ({ at: formatDate(point.date), value: point.value })), formatNumber),
    changepoints.length > 0 ? `${changepoints.length} ${changepoints.length === 1 ? "changepoint" : "changepoints"} shaded` : "",
  ]);

  return (
    <figure className="m-0 flex min-w-0 flex-col gap-1" data-checky-data={data}>
      <figcaption className="flex flex-wrap items-baseline gap-x-2">
        <span className="basis-full text-[13px] text-muted-foreground">{series.title}</span>
        <span className="text-lg font-semibold text-foreground tabular-nums">{formatNumber(last.value)}</span>
        <span className="text-xs text-muted-foreground" title={`${formatNumber(first.value)} at ${first.label}, ${formatNumber(last.value)} at ${last.label}`}>
          {relative(first.value, last.value)} since {first.label}
        </span>
      </figcaption>
      <svg className="block h-auto w-full overflow-visible" viewBox={`0 0 ${SIZE.width} ${SIZE.height}`} role="img" aria-label={`${series.title} at ${series.points.length} snapshots from ${formatDate(first.date)} to ${formatDate(last.date)}`}>
        {changepoints.map((point) => {
          const from = x(domain, Date.parse(point.windowFrom));
          const to = x(domain, Date.parse(point.windowTo));
          return (
            <rect key={point.note.id} className="fill-warning-strong/20" x={from} y={MARGIN.top} width={Math.max(3, to - from)} height={PLOT.height}>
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
        {close ? (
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
 * on a shared time axis. Changepoints are drawn as bands, the snapshots of the pair as lines.
 */
export function OverTime({ repo, series, changepoints, pair }: OverTimeProps) {
  const times = series.flatMap((entry) => entry.points.map((point) => Date.parse(point.date))).filter((time) => !Number.isNaN(time));
  if (times.length === 0) return <p className="text-[13px] text-muted-foreground">The export holds no repo metric per snapshot, so there is no history to draw.</p>;
  const min = Math.min(...times);
  const max = Math.max(...times);
  const years: number[] = [];
  for (let year = new Date(min).getUTCFullYear() + 1; Date.UTC(year, 0, 1) <= max; year++) years.push(year);
  const domain: Domain = { min, max, years };

  const snapshots = series[0]?.points ?? [];
  const value = (entry: TrendSeries, label: string) => entry.points.find((point) => point.label === label);

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,13rem),1fr))] gap-x-6 gap-y-5">
        {series.map((entry) => (
          <Chart key={entry.metric} series={entry} domain={domain} changepoints={changepoints} pair={pair} />
        ))}
      </div>
      <p className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted-foreground [&>span]:inline-flex [&>span]:items-center [&>span]:gap-2">
        <span>
          <i className="block size-2 rounded-full bg-chart-1" />
          full snapshot
        </span>
        <span>
          <i className="mx-0.5 block size-1.5 rounded-full bg-chart-1" />
          quarterly, metrics only
        </span>
        <span>
          <i className="block size-3 rounded-sm bg-warning-strong/20" />
          changepoint
        </span>
        <span>
          <i className="mx-1 block h-3 w-0 border-l border-dashed border-faint" />
          {pair.label}
        </span>
      </p>
      <Fold summary="Show the data" count={snapshots.length} className="text-[13px]" contentClassName="mt-2">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse [&_td]:border-b [&_td]:border-border [&_td]:py-1.5 [&_td]:pr-4 [&_td]:whitespace-nowrap [&_th]:border-b [&_th]:border-border [&_th]:py-1.5 [&_th]:pr-4 [&_th]:text-left [&_th]:text-xs [&_th]:font-medium [&_th]:whitespace-nowrap [&_th]:text-muted-foreground">
            <thead>
              <tr>
                <th>Snapshot</th>
                <th>Date</th>
                {series.map((entry) => (
                  <th key={entry.metric} className="text-right!">
                    {entry.title}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {snapshots.map((snapshot) => (
                <tr key={snapshot.label}>
                  <td className="font-mono">{snapshot.label}</td>
                  <td className="tabular-nums">{formatDate(snapshot.date)}</td>
                  {series.map((entry) => {
                    const point = value(entry, snapshot.label);
                    return (
                      <td key={entry.metric} className="text-right tabular-nums">
                        {point ? (
                          <NoteLink repo={repo} id={point.noteId} title="Open the metric note with its trace">
                            {formatNumber(point.value)}
                          </NoteLink>
                        ) : (
                          <span className="text-faint">none</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Fold>
    </div>
  );
}
