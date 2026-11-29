import { formatNumber, niceTicks } from "@/components/views/values";
import { monthOf } from "@/lib/cohort";
import type { Changepoint } from "@/lib/drift";
import { formatDate } from "@/lib/format";
import { indexedSummary, spreadLabels, type IndexedLine } from "@/lib/indexed";

interface IndexedChartProps {
  /** From indexedLines: the one that moved most first. */
  lines: readonly IndexedLine[];
  /** The snapshot every line is indexed to, "t0". */
  baseLabel: string;
  /** ISO date of the cutoff, drawn dashed. */
  cutoff: string;
  changepoints: readonly Changepoint[];
}

// The plot has a fixed height in pixels and stretches only in width. Text is HTML at a fixed size, so it reads
// the same on a phone and on a wide screen, and the label positions can be resolved here in pixels.
const PLOT_H = 220;
const PAD_TOP = 22;
const PAD_BOTTOM = 26;
const TOTAL_H = PAD_TOP + PLOT_H + PAD_BOTTOM;
/** Width of the x axis in the user units of the stretched SVG. */
const X_UNITS = 1000;
/** One label line of text-xs, so two labels never touch. */
const LABEL_GAP = 16;
const LEADER_W = 14;

const QUARTER = ["Q1", "Q2", "Q3", "Q4"];

/** A zero-length path with round caps: a dot that stays round although the SVG is stretched in width. */
const dot = (x: number, y: number) => `M${x.toFixed(2)},${y.toFixed(2)}h0`;

/**
 * Several repo metrics on one plot, each relative to its value at the base snapshot (= 100), so their movement
 * across the cutoff can be compared although their sizes differ by orders of magnitude. One hue: the line that
 * moved most is drawn full and heavier, the others lighter, and each is named at its end, not by colour.
 */
export function IndexedChart({ lines, baseLabel, cutoff, changepoints }: IndexedChartProps) {
  const times = lines.flatMap((line) => line.points.map((point) => Date.parse(point.date))).filter((time) => !Number.isNaN(time));
  const cutoffTime = Date.parse(cutoff);
  if (times.length === 0) return null;
  const bounds = Number.isNaN(cutoffTime) ? times : [...times, cutoffTime];
  const min = Math.min(...bounds);
  const max = Math.max(...bounds);
  const xAt = (time: number) => (max === min ? X_UNITS / 2 : ((time - min) / (max - min)) * X_UNITS);
  const percent = (time: number) => (xAt(time) / X_UNITS) * 100;

  // From zero, not from the lowest value: a line that rose 3% must look like 3%, and the baseline at 100 is marked.
  const high = Math.max(100, ...lines.flatMap((line) => line.points.map((point) => point.index)));
  const ticks = niceTicks(0, high, 5);
  const yMax = ticks.at(-1) || 100;
  const y = (index: number) => PLOT_H - (index / yMax) * PLOT_H;

  const ends = lines.map((line) => line.points.at(-1)!);
  const placed = spreadLabels(
    ends.map((end) => y(end.index)),
    LABEL_GAP,
    LABEL_GAP / 2,
    PLOT_H,
  );
  const byEnd = lines.map((line, index) => ({ line, index })).sort((a, b) => (placed[a.index] ?? 0) - (placed[b.index] ?? 0));

  const quarters: { time: number; text: string; year: boolean }[] = [];
  const start = new Date(min);
  for (let year = start.getUTCFullYear(), month = Math.ceil(start.getUTCMonth() / 3) * 3; ; month += 3) {
    const time = Date.UTC(year, month, 1);
    if (time > max) break;
    if (time >= min) {
      const date = new Date(time);
      const q = date.getUTCMonth() / 3;
      quarters.push({ time, text: q === 0 ? String(date.getUTCFullYear()) : (QUARTER[q] ?? ""), year: q === 0 });
    }
  }

  const lead = lines[0];
  const basePoint = lead?.points.find((point) => point.label === baseLabel);
  const baseTime = basePoint ? Date.parse(basePoint.date) : Number.NaN;
  const firstDate = lead?.points[0]?.date ?? "";
  const before = lead ? lead.points.filter((point) => Date.parse(point.date) < baseTime).length : 0;
  // The pair of a report need not start at the last snapshot before the cutoff; the caption says so only when it does.
  const lastBefore = lead ? lead.points.filter((point) => Date.parse(point.date) < cutoffTime).at(-1)?.label === baseLabel : false;
  const ordered = [...lines].sort((a, b) => b.last - a.last);
  const names = ordered.map((line) => line.title.toLowerCase());
  const ariaLabel = `${names.slice(0, -1).join(", ")} and ${names.at(-1)}, each relative to its value at ${baseLabel}, from ${formatDate(firstDate)} to ${formatDate(new Date(max).toISOString())}`;
  const strokeOf = (line: IndexedLine) => (line.lead ? "stroke-chart-1 [stroke-width:2.5]" : "stroke-chart-1/50 [stroke-width:1.5]");
  const cutoffAt = Number.isNaN(cutoffTime) ? null : percent(cutoffTime);

  const label = (line: IndexedLine) => (
    <>
      <span className={line.lead ? "font-medium text-foreground" : "text-muted-foreground"}>{line.title}</span>{" "}
      <span className="font-semibold text-foreground tabular-nums">{line.change}</span>
    </>
  );

  return (
    <figure className="m-0 flex min-w-0 flex-col gap-2" data-checky-data={indexedSummary(lines, baseLabel, cutoff, changepoints.length)}>
      <div className="grid grid-cols-[auto_minmax(0,1fr)] md:grid-cols-[auto_minmax(0,1fr)_auto]">
        <div className="relative pr-2" style={{ height: TOTAL_H }} aria-hidden="true">
          {/* An invisible widest tick sets the column width, since the visible ones are absolutely placed. */}
          <span className="invisible block h-0 overflow-hidden text-[11px] tabular-nums">{formatNumber(yMax)}</span>
          {ticks.map((tick) => (
            <span
              key={tick}
              className={`absolute right-2 text-[11px] leading-none tabular-nums ${tick === 100 ? "font-medium text-foreground" : "text-faint"}`}
              style={{ top: PAD_TOP + y(tick) - 5.5 }}
            >
              {formatNumber(tick)}
            </span>
          ))}
        </div>

        <div className="relative min-w-0" style={{ height: TOTAL_H }}>
          <svg
            className="absolute inset-x-0 block w-full overflow-visible"
            style={{ top: PAD_TOP, height: PLOT_H }}
            viewBox={`0 0 ${X_UNITS} ${PLOT_H}`}
            preserveAspectRatio="none"
            role="img"
            aria-label={ariaLabel}
          >
            {changepoints.map((point) => {
              const from = xAt(Date.parse(point.windowFrom));
              const to = xAt(Date.parse(point.windowTo));
              return (
                <rect key={point.note.id} className="fill-warning-strong/20" x={from} y={0} width={Math.max(3, to - from)} height={PLOT_H}>
                  <title>{`Changepoint between ${point.labelFrom} and ${point.labelTo}`}</title>
                </rect>
              );
            })}
            {ticks.map((tick) =>
              tick === 100 ? null : <line key={tick} className="stroke-border" x1={0} x2={X_UNITS} y1={y(tick)} y2={y(tick)} vectorEffect="non-scaling-stroke" />,
            )}
            <line className="stroke-border-strong" x1={0} x2={X_UNITS} y1={y(100)} y2={y(100)} vectorEffect="non-scaling-stroke" />
            {quarters.map((quarter) => (
              <line key={quarter.time} className="stroke-border-strong" x1={xAt(quarter.time)} x2={xAt(quarter.time)} y1={PLOT_H} y2={PLOT_H + (quarter.year ? 5 : 3)} vectorEffect="non-scaling-stroke" />
            ))}
            {cutoffAt !== null ? (
              <line className="stroke-faint [stroke-dasharray:3_3]" x1={xAt(cutoffTime)} x2={xAt(cutoffTime)} y1={-6} y2={PLOT_H} vectorEffect="non-scaling-stroke" />
            ) : null}
            {[...lines].reverse().map((line) => (
              <path
                key={line.metric}
                className={`fill-none ${strokeOf(line)} [stroke-linecap:round] [stroke-linejoin:round]`}
                d={line.points.map((point, index) => `${index === 0 ? "M" : "L"}${xAt(Date.parse(point.date)).toFixed(2)},${y(point.index).toFixed(2)}`).join(" ")}
                vectorEffect="non-scaling-stroke"
              />
            ))}
            {basePoint ? <path className="stroke-foreground [stroke-linecap:round] [stroke-width:6]" d={dot(xAt(baseTime), y(100))} vectorEffect="non-scaling-stroke" /> : null}
            {lines.map((line, index) => {
              const end = ends[index]!;
              return (
                <path
                  key={line.metric}
                  className={`${line.lead ? "stroke-chart-1" : "stroke-chart-1/60"} [stroke-linecap:round] [stroke-width:7]`}
                  d={dot(xAt(Date.parse(end.date)), y(end.index))}
                  vectorEffect="non-scaling-stroke"
                />
              );
            })}
            {lines.flatMap((line) =>
              line.points.map((point) => (
                <path
                  key={`${line.metric}:${point.noteId}`}
                  className="stroke-transparent [stroke-linecap:round] [stroke-width:12] hover:stroke-chart-1/25"
                  d={dot(xAt(Date.parse(point.date)), y(point.index))}
                  vectorEffect="non-scaling-stroke"
                >
                  <title>{`${line.title} at ${point.label} (${formatDate(point.date)}): ${formatNumber(point.value)}, index ${Math.round(point.index)}`}</title>
                </path>
              )),
            )}
          </svg>

          {cutoffAt !== null ? (
            <span
              className="absolute top-0 text-[11px] leading-4 whitespace-nowrap text-muted-foreground"
              style={cutoffAt > 70 ? { right: `calc(${100 - cutoffAt}% + 4px)` } : { left: `calc(${cutoffAt}% + 4px)` }}
            >
              cutoff, {monthOf(cutoff)}
            </span>
          ) : null}
          {quarters.map((quarter) => {
            const at = percent(quarter.time);
            const shift = at < 3 ? "translate-x-0" : at > 97 ? "-translate-x-full" : "-translate-x-1/2";
            return (
              <span
                key={quarter.time}
                className={`absolute text-[11px] leading-none tabular-nums ${shift} ${quarter.year ? "text-muted-foreground" : "hidden text-faint sm:block"}`}
                style={{ left: `${at}%`, top: PAD_TOP + PLOT_H + 9 }}
              >
                {quarter.text}
              </span>
            );
          })}
        </div>

        {/* Direct labels at the line ends. The column takes the width of its widest label, so none is cut off. */}
        <div className="relative hidden md:block" style={{ height: TOTAL_H, paddingLeft: LEADER_W + 4 }} aria-hidden="true">
          <div className="invisible flex h-0 flex-col overflow-hidden text-xs whitespace-nowrap">
            {lines.map((line) => (
              <span key={line.metric}>{label(line)}</span>
            ))}
          </div>
          <svg className="absolute left-0 overflow-visible" style={{ top: PAD_TOP, height: PLOT_H, width: LEADER_W }}>
            {lines.map((line, index) => {
              const from = y(ends[index]!.index);
              const to = placed[index] ?? from;
              return Math.abs(to - from) < 1 ? (
                <line key={line.metric} className="stroke-faint" x1={2} x2={LEADER_W} y1={from} y2={from} />
              ) : (
                <polyline key={line.metric} className="fill-none stroke-faint" points={`2,${from} ${LEADER_W / 2},${to} ${LEADER_W},${to}`} />
              );
            })}
          </svg>
          {byEnd.map(({ line, index }) => (
            <span key={line.metric} className="absolute text-xs leading-4 whitespace-nowrap" style={{ top: PAD_TOP + (placed[index] ?? 0) - 8, left: LEADER_W + 4 }}>
              {label(line)}
            </span>
          ))}
        </div>
      </div>

      {/* A phone has no room for a label column: the same labels as a list, top line first. */}
      <ul className="flex flex-col gap-1 text-xs md:hidden">
        {byEnd.map(({ line }) => (
          <li key={line.metric} className="flex items-center gap-2">
            <i className={`block w-4 shrink-0 rounded-full ${line.lead ? "h-[3px] bg-chart-1" : "h-0.5 bg-chart-1/50"}`} aria-hidden="true" />
            <span>{label(line)}</span>
          </li>
        ))}
      </ul>

      <figcaption className="text-xs text-muted-foreground">
        Each line is the measure relative to its value at {baseLabel}
        {lastBefore ? ", the last snapshot before the cutoff" : ", the earlier snapshot of the comparison"} ({baseLabel} = 100, where the lines meet), on an axis from 0. Snapshots start in{" "}
        {monthOf(firstDate)}, {before === 0 ? `none before ${baseLabel}` : `${before} before ${baseLabel}`}.
        {changepoints.length > 0 ? " The shaded bands are restructurings found in the history." : ""}
      </figcaption>
    </figure>
  );
}
