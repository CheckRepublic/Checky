import { Fold } from "@/components/Fold";
import { NoteLink } from "@/components/NoteLink";
import { subTitle } from "@/components/type";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { joinClauses, seriesSummary, topList } from "@/lib/chartSummary";
import { formatDate } from "@/lib/format";
import type { Note } from "@/lib/types";
import { cn } from "@/lib/utils";
import { expandRows, firstValue, prepareRows, rowValue, runQuery, type Prepare, type ViewQuery } from "@/lib/viewQuery";

import { BlockCaption } from "./BlockCaption";
import { BlockEmpty, blockFrame } from "./blocks";
import { fieldLabel, formatNumber as plainNumber, formatRowNumber, isIsoDate, niceTicks, plainValue } from "./values";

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
  /** A list inside the payload: one mark per entry of it, and x, y and color are fields of an entry. */
  rows?: string;
  /** The heading of the block. */
  title?: string;
  /** The steps that shape the rows: filter, derive, group, sort, limit. */
  prepare?: Prepare;
  /** One of several small charts side by side: a small drawing under the name of its measure, no data table. */
  compact?: boolean;
}

interface Point {
  /** Unique among the points of the chart. */
  key: string;
  /** The value as the reader expects it: a share as a percentage, minutes as a time. */
  yText: string;
  note: Note;
  x: unknown;
  xText: string;
  y: number;
  series: string;
}

type XKind = "time" | "number" | "category";

const MAX_FACETS = 12;

const TICK = "fill-faint font-mono text-[11px] tabular-nums";
const VALUE = "text-right font-mono text-xs text-foreground tabular-nums";
const NOTE = "text-xs text-muted-foreground";
const FACETS = "grid grid-cols-[repeat(auto-fill,minmax(min(100%,230px),1fr))] gap-x-6 gap-y-4";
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
    if (kind === "number") return plainNumber(value);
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
  /** How a number of the vertical axis reads. */
  format: (value: number) => string;
}

/** One line on its axes. All numbers are fixed, so the same data gives the same picture. */
function LinePanel({ points, scale, yTicks, small, label, format }: PanelProps) {
  const width = small ? 280 : 720;
  const height = small ? 150 : 250;
  const margin = { top: 12, right: small ? 44 : 60, bottom: 26, left: 44 };
  const plotWidth = width - margin.left - margin.right;
  const plotHeight = height - margin.top - margin.bottom;
  const yMin = yTicks[0] ?? 0;
  const yMax = yTicks.at(-1) ?? 1;
  const px = (value: number) => (scale.max === scale.min ? margin.left + plotWidth / 2 : margin.left + ((value - scale.min) / (scale.max - scale.min)) * plotWidth);
  const py = (value: number) => margin.top + plotHeight - ((value - yMin) / (yMax - yMin || 1)) * plotHeight;

  const sorted = [...points].sort((a, b) => scale.position(a) - scale.position(b) || a.key.localeCompare(b.key));
  const path = sorted.map((point, index) => `${index === 0 ? "M" : "L"}${px(scale.position(point)).toFixed(1)},${py(point.y).toFixed(1)}`).join(" ");
  const last = sorted.at(-1);
  const ticks = small && scale.ticks.length > 2 ? [scale.ticks[0], scale.ticks.at(-1)].filter((tick) => tick !== undefined) : scale.ticks;

  return (
    <svg className="block h-auto w-full max-w-[760px] overflow-visible" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label} preserveAspectRatio="xMidYMid meet">
      {yTicks.map((tick) => (
        <g key={tick}>
          <line className={tick === 0 ? "stroke-border-strong" : "stroke-border"} x1={margin.left} x2={width - margin.right} y1={py(tick)} y2={py(tick)} />
          <text className={TICK} x={margin.left - 7} y={py(tick) + 3.5} textAnchor="end">
            {format(tick)}
          </text>
        </g>
      ))}
      {ticks.map((tick, index) => (
        <text
          key={`${tick.value}:${index}`}
          className={TICK}
          x={px(tick.value)}
          y={height - 8}
          textAnchor={ticks.length === 1 ? "middle" : index === 0 ? "start" : index === ticks.length - 1 ? "end" : "middle"}
        >
          {tick.label}
        </text>
      ))}
      {sorted.length > 1 ? <path className="fill-none stroke-chart-1 stroke-2 [stroke-linecap:round] [stroke-linejoin:round]" d={path} /> : null}
      {sorted.length <= 24
        ? sorted.map((point) => <circle key={point.key} className="fill-chart-1 stroke-card stroke-2" cx={px(scale.position(point))} cy={py(point.y)} r={4} />)
        : null}
      {last ? (
        <text className="fill-foreground font-mono text-[11px] font-semibold tabular-nums" x={px(scale.position(last)) + 8} y={py(last.y) + 4}>
          {last.yText}
        </text>
      ) : null}
      {sorted.map((point) => (
        <circle key={`hit:${point.key}`} className="fill-transparent stroke-none hover:stroke-chart-1 hover:stroke-[1.5]" cx={px(scale.position(point))} cy={py(point.y)} r={10}>
          <title>{`${point.xText}: ${point.yText}${point.series ? ` (${point.series})` : ""}`}</title>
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
    <ul
      className={cn(
        "m-0 grid max-w-[760px] list-none items-center gap-x-3 gap-y-1.5 p-0",
        signed ? "grid-cols-[minmax(90px,max-content)_minmax(80px,1fr)_max-content]" : "grid-cols-[minmax(90px,max-content)_minmax(120px,1fr)]",
      )}
    >
      {points.map((point) => {
        const at = (point.y - min) / span;
        return (
          <li key={point.key} className="contents">
            <NoteLink repo={repo} id={point.note.id} className="max-w-[44ch] truncate text-[13px]" title={`${point.xText}: open the note with its trace`}>
              {point.xText || point.note.id}
            </NoteLink>
            {signed ? (
              <>
                <span className="relative h-3.5 rounded-sm bg-muted" title={`${point.xText}: ${point.yText}`}>
                  <i
                    className={cn("absolute inset-y-0 min-w-0.5 bg-chart-1", point.y < 0 ? "rounded-l-sm" : "rounded-r-sm")}
                    style={{ left: `${(Math.min(zero, at) * 100).toFixed(2)}%`, width: `${(Math.abs(at - zero) * 100).toFixed(2)}%` }}
                  />
                </span>
                <span className={VALUE}>{point.yText}</span>
              </>
            ) : (
              // The value stands at the tip of its bar. The bar leaves room for it at the end of the row.
              <span className="flex min-w-0 items-center gap-2 border-l border-border-strong" title={`${point.xText}: ${point.yText}`}>
                <i className="block h-3.5 min-w-0.5 flex-none rounded-r-sm bg-chart-1" style={{ width: `calc((100% - 64px) * ${at.toFixed(4)})` }} />
                <span className={VALUE}>{point.yText}</span>
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** A line or bar chart of one number per note. Measurements are drawn in the colour of deterministic notes. */
export async function Chart({ repo, query, mark, x, y, color, rows: list, title, prepare, compact = false }: ChartProps) {
  const result = await runQuery(repo, query);
  const points: Point[] = [];
  let skipped = 0;
  const all = prepareRows(expandRows(result.notes, list), prepare);
  for (const row of all) {
    const value = firstValue(rowValue(row, y));
    if (typeof value !== "number" || !Number.isFinite(value)) {
      skipped++;
      continue;
    }
    const xValue = firstValue(rowValue(row, x));
    points.push({
      key: row.key, note: row.note, x: xValue, xText: plainValue(xValue), y: value, yText: formatRowNumber(row, y, value),
      series: color ? plainValue(firstValue(rowValue(row, color))) || "(none)" : "",
    });
  }
  const first = all[0];
  const formatNumber = (value: number) => (first ? formatRowNumber(first, y, value) : plainNumber(value));

  const detail = `${fieldLabel(y)} by ${fieldLabel(x).toLowerCase()}${color ? `, one chart per ${fieldLabel(color).toLowerCase()}` : ""}`;
  const caption = (
    <BlockCaption name={mark === "bar" ? "Bar chart" : "Line chart"} query={query} result={result} detail={detail} title={title}
      entries={list ? { count: all.length, of: fieldLabel(list) } : undefined} />
  );
  if (points.length === 0) {
    return (
      <figure className={blockFrame}>
        {caption}
        <BlockEmpty>
          {result.total === 0 ? "No note matches this query." : `None of the ${all.length} ${list ? "entries" : "notes"} has a number in the field "${y}".`}
        </BlockEmpty>
      </figure>
    );
  }

  const allSeries = [...new Set(points.map((point) => point.series))].sort((a, b) => a.localeCompare(b));
  const series = allSeries.slice(0, MAX_FACETS);
  const shown = points.filter((point) => series.includes(point.series));
  const faceted = allSeries.length > 1;
  const notes: string[] = [];
  if (skipped > 0) notes.push(`${skipped} ${list ? (skipped === 1 ? "entry has" : "entries have") : skipped === 1 ? "note has" : "notes have"} no number in "${y}" and ${skipped === 1 ? "is" : "are"} left out.`);
  if (allSeries.length > series.length) notes.push(`${allSeries.length - series.length} more series are in the data table only.`);

  let body;
  if (mark === "bar") {
    // Bars over a date keep the order of time. Bars over names are a ranking: the largest first,
    // and when there are too many, the largest ones are the ones that stay.
    const ranked = xKindOf(shown) !== "time";
    const pick = (rows: Point[]): Point[] => {
      if (!ranked) return rows.slice(0, MAX_BARS);
      const largest = [...rows].sort((a, b) => Math.abs(b.y) - Math.abs(a.y) || a.key.localeCompare(b.key)).slice(0, MAX_BARS);
      return largest.sort((a, b) => b.y - a.y || a.key.localeCompare(b.key));
    };
    const perSeries = series.map((name) => ({ name, rows: shown.filter((point) => point.series === name) }));
    const cut = perSeries.some((entry) => entry.rows.length > MAX_BARS);
    if (cut) notes.push(ranked ? `Each chart shows its ${MAX_BARS} largest bars. The data table holds the others.` : `Each chart shows its first ${MAX_BARS} bars.`);
    const displayed = perSeries.map(({ name, rows }) => ({ name, rows: pick(rows) }));
    const values = displayed.flatMap(({ rows }) => rows.map((point) => point.y));
    const min = Math.min(0, ...values);
    const max = Math.max(0, ...values);
    body = faceted ? (
      <div className={FACETS}>
        {displayed.map((entry) => (
          <section key={entry.name} className="min-w-0">
            <h4 className={cn(subTitle, "mb-1 truncate")}>{entry.name}</h4>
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
      <div className={FACETS}>
        {series.map((name) => (
          <section key={name} className="min-w-0">
            <h4 className={cn(subTitle, "mb-1 truncate")}>{name}</h4>
            <LinePanel points={shown.filter((point) => point.series === name)} scale={scale} yTicks={yTicks} small label={`${detail}: ${name}`} format={formatNumber} />
          </section>
        ))}
      </div>
    ) : (
      <LinePanel points={shown} scale={scale} yTicks={yTicks} small={compact} label={detail} format={formatNumber} />
    );
  }

  // What Checky reads of the chart: per series its peak and its ends (a line, bars over time) or its largest bars.
  const axis = buildScale(shown);
  const rows = (name: string) => shown.filter((point) => point.series === name).sort((a, b) => axis.position(a) - axis.position(b) || a.key.localeCompare(b.key));
  const summaryOf = (name: string, label: string) =>
    mark === "bar" && axis.kind !== "time"
      ? `${label}: largest ${topList(rows(name).map((point) => ({ name: point.xText || point.note.id, value: point.y })), 3, formatNumber)}`
      : seriesSummary(label, rows(name).map((point) => ({ at: point.xText, value: point.y })), formatNumber);
  const data = faceted
    ? joinClauses([`${series.length} series of ${detail}`, ...series.map((name) => summaryOf(name, name).split("; ")[0] ?? "")])
    : summaryOf(series[0] ?? "", fieldLabel(y));

  if (compact) {
    return (
      <figure className="m-0 flex min-w-0 flex-col gap-1.5" data-checky-data={data}>
        <figcaption className={cn(subTitle, "truncate")} title={y}>
          {title || fieldLabel(y)}
        </figcaption>
        <div className="min-w-0">{body}</div>
      </figure>
    );
  }

  return (
    <figure className={blockFrame} data-checky-data={data}>
      {caption}
      <div className="min-w-0">{body}</div>
      {notes.map((text) => (
        <p key={text} className={NOTE}>
          {text}
        </p>
      ))}
      <Fold summary="Data of this chart" className="text-[13px]" contentClassName="mt-1">
        <Table className="text-[13px]">
          <TableHeader>
            <TableRow>
              <TableHead className="h-8 pl-0">{fieldLabel(x)}</TableHead>
              {color ? <TableHead className="h-8">{fieldLabel(color)}</TableHead> : null}
              <TableHead className="h-8 text-right">{fieldLabel(y)}</TableHead>
              <TableHead className="h-8 pr-0">Note</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {points.slice(0, MAX_TABLE_ROWS).map((point) => (
              <TableRow key={point.key}>
                <TableCell className="py-1.5 pl-0 whitespace-normal">{point.xText}</TableCell>
                {color ? <TableCell className="py-1.5 whitespace-normal">{point.series}</TableCell> : null}
                <TableCell className="py-1.5 text-right font-mono tabular-nums">{point.yText}</TableCell>
                <TableCell className="py-1.5 pr-0 text-faint">
                  <NoteLink repo={repo} id={point.note.id} />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {points.length > MAX_TABLE_ROWS ? <p className={cn(NOTE, "mt-1")}>First {MAX_TABLE_ROWS} of {points.length} rows.</p> : null}
      </Fold>
    </figure>
  );
}
