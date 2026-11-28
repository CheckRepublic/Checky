import { NoteLink } from "@/components/NoteLink";
import { formatNumber, niceTicks } from "@/components/views/values";
import type { Changepoint, PairInfo, TrendPoint, TrendSeries } from "@/lib/drift";
import { formatDate } from "@/lib/format";

import styles from "./OverTime.module.css";

interface OverTimeProps {
  repo: string;
  series: readonly TrendSeries[];
  changepoints: readonly Changepoint[];
  /** The pair the page shows. Its two snapshots are marked on every chart. */
  pair: PairInfo;
}

const SIZE = { width: 320, height: 168 };
const MARGIN = { top: 14, right: 16, bottom: 34, left: 46 };
const PLOT = { width: SIZE.width - MARGIN.left - MARGIN.right, height: SIZE.height - MARGIN.top - MARGIN.bottom };

/** 716214 gives "716k", 1463672 gives "1.46M". Small numbers stay as they are. */
function compact(value: number): string {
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

  return (
    <figure className={styles.chart}>
      <figcaption className={styles.head}>
        <span className={styles.title}>{series.title}</span>
        <span className={styles.now}>{formatNumber(last.value)}</span>
        <span className={styles.delta} title={`${formatNumber(first.value)} at ${first.label}, ${formatNumber(last.value)} at ${last.label}`}>
          {relative(first.value, last.value)} since {first.label}
        </span>
      </figcaption>
      <svg className={styles.svg} viewBox={`0 0 ${SIZE.width} ${SIZE.height}`} role="img" aria-label={`${series.title} at ${series.points.length} snapshots from ${formatDate(first.date)} to ${formatDate(last.date)}`}>
        {changepoints.map((point) => {
          const from = x(domain, Date.parse(point.windowFrom));
          const to = x(domain, Date.parse(point.windowTo));
          return (
            <rect key={point.note.id} className={styles.band} x={from} y={MARGIN.top} width={Math.max(3, to - from)} height={PLOT.height}>
              <title>{`Changepoint between ${point.labelFrom} and ${point.labelTo}`}</title>
            </rect>
          );
        })}
        {ticks.map((tick) => (
          <g key={tick}>
            <line className={styles.grid} x1={MARGIN.left} x2={SIZE.width - MARGIN.right} y1={y(tick)} y2={y(tick)} />
            <text className={styles.tick} x={MARGIN.left - 7} y={y(tick) + 3.5} textAnchor="end">
              {compact(tick)}
            </text>
          </g>
        ))}
        {domain.years.map((year) => {
          const at = x(domain, Date.UTC(year, 0, 1));
          return (
            <g key={year}>
              <line className={styles.yearLine} x1={at} x2={at} y1={bottom} y2={bottom + 4} />
              <text className={styles.tick} x={at} y={bottom + 14} textAnchor="middle">
                {year}
              </text>
            </g>
          );
        })}
        {marks.map((mark, index) => (
          <line key={`${mark.label}:${index}`} className={styles.pairLine} x1={mark.at} x2={mark.at} y1={MARGIN.top} y2={bottom + 16} />
        ))}
        {close ? (
          <text className={styles.pairLabel} x={Math.min(SIZE.width - 4, ((marks[0]?.at ?? 0) + (marks[1]?.at ?? 0)) / 2)} y={SIZE.height - 4} textAnchor="middle">
            {pair.label}
          </text>
        ) : (
          marks.map((mark, index) => (
            <text key={`${mark.label}:${index}`} className={styles.pairLabel} x={mark.at} y={SIZE.height - 4} textAnchor={mark.at > SIZE.width - 40 ? "end" : mark.at < MARGIN.left + 12 ? "start" : "middle"}>
              {mark.label}
            </text>
          ))
        )}
        {series.points.length > 1 ? <path className={styles.line} d={path} /> : null}
        {series.points.map((point) => (
          <circle key={point.noteId} className={point.key ? styles.keyMarker : styles.marker} {...at(point)} r={point.key ? 4 : 2.5} />
        ))}
        {series.points.map((point) => (
          <circle key={`hit:${point.noteId}`} className={styles.hit} {...at(point)} r={9}>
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
  if (times.length === 0) return <p className="muted">The export holds no repo metric per snapshot, so there is no history to draw.</p>;
  const min = Math.min(...times);
  const max = Math.max(...times);
  const years: number[] = [];
  for (let year = new Date(min).getUTCFullYear() + 1; Date.UTC(year, 0, 1) <= max; year++) years.push(year);
  const domain: Domain = { min, max, years };

  const snapshots = series[0]?.points ?? [];
  const value = (entry: TrendSeries, label: string) => entry.points.find((point) => point.label === label);

  return (
    <div className={styles.overTime}>
      <div className={styles.charts}>
        {series.map((entry) => (
          <Chart key={entry.metric} series={entry} domain={domain} changepoints={changepoints} pair={pair} />
        ))}
      </div>
      <p className={styles.legend}>
        <span>
          <i className={styles.keyDot} />
          snapshot with full analysis
        </span>
        <span>
          <i className={styles.lightDot} />
          quarterly snapshot, metrics only
        </span>
        <span>
          <i className={styles.bandKey} />
          changepoint: a step in which the module graph changed more than in the other steps
        </span>
        <span>
          <i className={styles.pairKey} />
          the two snapshots of {pair.label}
        </span>
      </p>
      <details className={styles.data}>
        <summary>Data of these charts: {snapshots.length} snapshots</summary>
        <div className={styles.dataScroll}>
          <table>
            <thead>
              <tr>
                <th>Snapshot</th>
                <th>Date</th>
                {series.map((entry) => (
                  <th key={entry.metric} className={styles.right}>
                    {entry.title}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {snapshots.map((snapshot) => (
                <tr key={snapshot.label}>
                  <td className="mono">{snapshot.label}</td>
                  <td className="num">{formatDate(snapshot.date)}</td>
                  {series.map((entry) => {
                    const point = value(entry, snapshot.label);
                    return (
                      <td key={entry.metric} className={styles.right}>
                        {point ? (
                          <NoteLink repo={repo} id={point.noteId} title="Open the metric note with its trace">
                            {formatNumber(point.value)}
                          </NoteLink>
                        ) : (
                          <span className="faint">none</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
