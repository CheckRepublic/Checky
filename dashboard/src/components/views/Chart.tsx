import { NoteLink } from "@/components/NoteLink";
import { formatDate } from "@/lib/format";
import type { Note } from "@/lib/types";
import { fieldValue, firstValue, runQuery, type ViewQuery } from "@/lib/viewQuery";

import { BlockCaption } from "./BlockCaption";
import styles from "./Chart.module.css";
import { fieldLabel, formatNumber, isIsoDate, niceTicks, plainValue } from "./values";
import shared from "./views.module.css";

interface ChartProps {
  repo: string;
  query: ViewQuery;
  mark: "line" | "bar";
  /** Field on the horizontal axis (line) or the label of a bar. */
  x: string;
  /** Field with the number. */
  y: string;
  /** Field that splits the notes into series. Each series gets its own small chart on shared axes. */
  color?: string;
}

interface Point {
  note: Note;
  x: unknown;
  xText: string;
  y: number;
  series: string;
}

type XKind = "time" | "number" | "category";

const MAX_FACETS = 12;
const MAX_BARS = 30;
const MAX_TABLE_ROWS = 100;

function xKindOf(points: readonly Point[]): XKind {
  if (points.every((point) => isIsoDate(point.x))) return "time";
  if (points.every((point) => typeof point.x === "number")) return "number";
  return "category";
}

interface Scale {
  kind: XKind;
  min: number;
  max: number;
  ticks: { value: number; label: string }[];
  position: (point: Point) => number;
}

function buildScale(points: readonly Point[]): Scale {
  const kind = xKindOf(points);
  const categories = kind === "category" ? [...new Set(points.map((point) => point.xText))] : [];
  const position = (point: Point): number =>
    kind === "time" ? Date.parse(point.x as string) : kind === "number" ? (point.x as number) : categories.indexOf(point.xText);
  const values = [...new Set(points.map(position))].sort((a, b) => a - b);
  const min = values[0] ?? 0;
  const max = values.at(-1) ?? 1;
  const label = (value: number, exact: boolean): string => {
    if (kind === "time") return exact ? formatDate(new Date(value).toISOString()) : new Date(value).toISOString().slice(0, 7);
    if (kind === "number") return formatNumber(value);
    const text = categories[value] ?? "";
    return text.length > 16 ? `${text.slice(0, 15)}...` : text;
  };
  const ticks =
    values.length <= 6
      ? values.map((value) => ({ value, label: label(value, true) }))
      : [0, 0.25, 0.5, 0.75, 1].map((share) => {
          const value = kind === "category" ? Math.round(min + (max - min) * share) : min + (max - min) * share;
          return { value, label: label(value, false) };
        });
  return { kind, min, max, ticks, position };
}

interface PanelProps {
  points: readonly Point[];
  scale: Scale;
  yTicks: readonly number[];
  small: boolean;
  label: string;
}

/** One line on its axes. All numbers are fixed, so the same data gives the same picture. */
function LinePanel({ points, scale, yTicks, small, label }: PanelProps) {
  const width = small ? 280 : 720;
  const height = small ? 150 : 250;
  const margin = { top: 12, right: small ? 44 : 60, bottom: 26, left: 44 };
  const plotWidth = width - margin.left - margin.right;
  const plotHeight = height - margin.top - margin.bottom;
  const yMin = yTicks[0] ?? 0;
  const yMax = yTicks.at(-1) ?? 1;
  const px = (value: number) => (scale.max === scale.min ? margin.left + plotWidth / 2 : margin.left + ((value - scale.min) / (scale.max - scale.min)) * plotWidth);
  const py = (value: number) => margin.top + plotHeight - ((value - yMin) / (yMax - yMin || 1)) * plotHeight;

  const sorted = [...points].sort((a, b) => scale.position(a) - scale.position(b) || a.note.id.localeCompare(b.note.id));
  const path = sorted.map((point, index) => `${index === 0 ? "M" : "L"}${px(scale.position(point)).toFixed(1)},${py(point.y).toFixed(1)}`).join(" ");
  const last = sorted.at(-1);
  const ticks = small && scale.ticks.length > 2 ? [scale.ticks[0], scale.ticks.at(-1)].filter((tick) => tick !== undefined) : scale.ticks;

  return (
    <svg className={styles.svg} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label} preserveAspectRatio="xMidYMid meet">
      {yTicks.map((tick) => (
        <g key={tick}>
          <line className={tick === 0 ? styles.baseline : styles.grid} x1={margin.left} x2={width - margin.right} y1={py(tick)} y2={py(tick)} />
          <text className={styles.tick} x={margin.left - 7} y={py(tick) + 3.5} textAnchor="end">
            {formatNumber(tick)}
          </text>
        </g>
      ))}
      {ticks.map((tick, index) => (
        <text
          key={`${tick.value}:${index}`}
          className={styles.tick}
          x={px(tick.value)}
          y={height - 8}
          textAnchor={ticks.length === 1 ? "middle" : index === 0 ? "start" : index === ticks.length - 1 ? "end" : "middle"}
        >
          {tick.label}
        </text>
      ))}
      {sorted.length > 1 ? <path className={styles.line} d={path} /> : null}
      {sorted.length <= 24
        ? sorted.map((point) => <circle key={point.note.id} className={styles.marker} cx={px(scale.position(point))} cy={py(point.y)} r={4} />)
        : null}
      {last ? (
        <text className={styles.end} x={px(scale.position(last)) + 8} y={py(last.y) + 4}>
          {formatNumber(last.y)}
        </text>
      ) : null}
      {sorted.map((point) => (
        <circle key={`hit:${point.note.id}`} className={styles.hit} cx={px(scale.position(point))} cy={py(point.y)} r={10}>
          <title>{`${point.xText}: ${formatNumber(point.y)}${point.series ? ` (${point.series})` : ""}`}</title>
        </circle>
      ))}
    </svg>
  );
}

function Bars({ repo, points, min, max }: { repo: string; points: readonly Point[]; min: number; max: number }) {
  const span = max - min || 1;
  const zero = (0 - min) / span;
  const signed = min < 0;
  return (
    <ul className={`${styles.bars} ${signed ? styles.signed : ""}`}>
      {points.map((point) => {
        const at = (point.y - min) / span;
        return (
          <li key={point.note.id} className={styles.bar}>
            <NoteLink repo={repo} id={point.note.id} className={styles.barLabel} title={`${point.xText}: open the note with its trace`}>
              {point.xText || point.note.id}
            </NoteLink>
            {signed ? (
              <>
                <span className={styles.barTrack} title={`${point.xText}: ${formatNumber(point.y)}`}>
                  <i
                    className={point.y < 0 ? styles.negative : undefined}
                    style={{ left: `${(Math.min(zero, at) * 100).toFixed(2)}%`, width: `${(Math.abs(at - zero) * 100).toFixed(2)}%` }}
                  />
                </span>
                <span className={styles.barValue}>{formatNumber(point.y)}</span>
              </>
            ) : (
              // The value stands at the tip of its bar. The bar leaves room for it at the end of the row.
              <span className={styles.barRow} title={`${point.xText}: ${formatNumber(point.y)}`}>
                <i style={{ width: `calc((100% - 64px) * ${at.toFixed(4)})` }} />
                <span className={styles.barValue}>{formatNumber(point.y)}</span>
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** A line or bar chart of one number per note. Measurements are drawn in the colour of deterministic notes. */
export async function Chart({ repo, query, mark, x, y, color }: ChartProps) {
  const result = await runQuery(repo, query);
  const points: Point[] = [];
  let skipped = 0;
  for (const note of result.notes) {
    const value = firstValue(fieldValue(note, y));
    if (typeof value !== "number" || !Number.isFinite(value)) {
      skipped++;
      continue;
    }
    const xValue = firstValue(fieldValue(note, x));
    points.push({ note, x: xValue, xText: plainValue(xValue), y: value, series: color ? plainValue(firstValue(fieldValue(note, color))) || "(none)" : "" });
  }

  const detail = `${fieldLabel(y)} by ${fieldLabel(x).toLowerCase()}${color ? `, one chart per ${fieldLabel(color).toLowerCase()}` : ""}`;
  const caption = <BlockCaption name={mark === "bar" ? "Bar chart" : "Line chart"} query={query} result={result} detail={detail} />;
  if (points.length === 0) {
    return (
      <figure className={shared.block}>
        {caption}
        <p className={shared.emptyBlock}>
          {result.total === 0 ? "No note matches this query." : `None of the ${result.notes.length} notes has a number in the field "${y}".`}
        </p>
      </figure>
    );
  }

  const allSeries = [...new Set(points.map((point) => point.series))].sort((a, b) => a.localeCompare(b));
  const series = allSeries.slice(0, MAX_FACETS);
  const shown = points.filter((point) => series.includes(point.series));
  const faceted = allSeries.length > 1;
  const notes: string[] = [];
  if (skipped > 0) notes.push(`${skipped} ${skipped === 1 ? "note has" : "notes have"} no number in "${y}" and ${skipped === 1 ? "is" : "are"} left out.`);
  if (allSeries.length > series.length) notes.push(`${allSeries.length - series.length} more series are in the data table only.`);

  let body;
  if (mark === "bar") {
    // Bars over a date keep the order of time. Bars over names are a ranking: the largest first,
    // and when there are too many, the largest ones are the ones that stay.
    const ranked = xKindOf(shown) !== "time";
    const pick = (rows: Point[]): Point[] => {
      if (!ranked) return rows.slice(0, MAX_BARS);
      const largest = [...rows].sort((a, b) => Math.abs(b.y) - Math.abs(a.y) || a.note.id.localeCompare(b.note.id)).slice(0, MAX_BARS);
      return largest.sort((a, b) => b.y - a.y || a.note.id.localeCompare(b.note.id));
    };
    const perSeries = series.map((name) => ({ name, rows: shown.filter((point) => point.series === name) }));
    const cut = perSeries.some((entry) => entry.rows.length > MAX_BARS);
    if (cut) notes.push(ranked ? `Each chart shows its ${MAX_BARS} largest bars. The data table holds the others.` : `Each chart shows its first ${MAX_BARS} bars.`);
    const displayed = perSeries.map(({ name, rows }) => ({ name, rows: pick(rows) }));
    const values = displayed.flatMap(({ rows }) => rows.map((point) => point.y));
    const min = Math.min(0, ...values);
    const max = Math.max(0, ...values);
    body = faceted ? (
      <div className={styles.facets}>
        {displayed.map((entry) => (
          <section key={entry.name} className={styles.facet}>
            <h4 className={styles.facetTitle}>{entry.name}</h4>
            <Bars repo={repo} points={entry.rows} min={min} max={max} />
          </section>
        ))}
      </div>
    ) : (
      <Bars repo={repo} points={displayed[0]?.rows ?? []} min={min} max={max} />
    );
  } else {
    const scale = buildScale(shown);
    const low = Math.min(...shown.map((point) => point.y));
    const high = Math.max(...shown.map((point) => point.y));
    const yTicks = niceTicks(low >= 0 ? 0 : low, high <= 0 ? 0 : high, 4);
    body = faceted ? (
      <div className={styles.facets}>
        {series.map((name) => (
          <section key={name} className={styles.facet}>
            <h4 className={styles.facetTitle}>{name}</h4>
            <LinePanel points={shown.filter((point) => point.series === name)} scale={scale} yTicks={yTicks} small label={`${detail}: ${name}`} />
          </section>
        ))}
      </div>
    ) : (
      <LinePanel points={shown} scale={scale} yTicks={yTicks} small={false} label={detail} />
    );
  }

  return (
    <figure className={shared.block}>
      {caption}
      <div className={styles.chart}>{body}</div>
      {notes.map((text) => (
        <p key={text} className={styles.note}>
          {text}
        </p>
      ))}
      <details className={styles.data}>
        <summary>Data of this chart</summary>
        <table>
          <thead>
            <tr>
              <th>{fieldLabel(x)}</th>
              {color ? <th>{fieldLabel(color)}</th> : null}
              <th className={styles.right}>{fieldLabel(y)}</th>
              <th>Note</th>
            </tr>
          </thead>
          <tbody>
            {points.slice(0, MAX_TABLE_ROWS).map((point) => (
              <tr key={point.note.id}>
                <td>{point.xText}</td>
                {color ? <td>{point.series}</td> : null}
                <td className={styles.right}>{formatNumber(point.y)}</td>
                <td>
                  <NoteLink repo={repo} id={point.note.id} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {points.length > MAX_TABLE_ROWS ? <p className={styles.note}>First {MAX_TABLE_ROWS} of {points.length} rows.</p> : null}
      </details>
    </figure>
  );
}
