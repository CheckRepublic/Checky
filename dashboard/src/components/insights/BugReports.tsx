import { Fold } from "@/components/Fold";
import { Panel } from "@/components/Panel";
import { statValue } from "@/components/Tiles";
import { niceTicks } from "@/components/views/values";
import { getNotes } from "@/lib/board";
import { bugAria, bugSummary, lastFullMonth, lastMedian, monthWords, parseBugReports, RECENT_MONTHS, reports, shownRows, type BugMonth } from "@/lib/bugReports";
import { plainNumber } from "@/lib/chartSummary";
import { monthName } from "@/lib/insightsFacts";

// "Bug reports over time": the field "bugs" of the work.facts note, one note for the repository over its whole
// history. A line of the bug reports open at the end of each month, and under it the bars of the reports opened
// (up) and closed (down) in each month. The line and the bars have scales of their own: the open reports are
// many more than a month opens. Measured, so the panel carries no model mark. The note counts issues and names
// nobody (docs/adr/0314). An export without the note, or a repository without issue notes, draws no panel.

// The y positions in px. The x positions are percentages, so the chart fills its box at any width while its
// 11px labels keep their size. Below MIN_WIDTH the chart scrolls inside its box.
const HEIGHT = 236;
const LINE = { top: 10, bottom: 116 };
const BARS = { mid: 172, half: 38 };
const AXIS_Y = HEIGHT - 4;
const AXIS_WIDTH = 36;

const OPENED = "fill-warning-strong/75";
const CLOSED = "fill-success/75";

function Figure({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <dl className="flex min-w-0 flex-col gap-0.5">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className={statValue}>{value}</dd>
      {hint ? <dd className="text-sm text-muted-foreground">{hint}</dd> : null}
    </dl>
  );
}

/** The months the axis names: the first and the last month, and every January not too close to them. */
function axisLabels(rows: readonly BugMonth[]): { index: number; text: string }[] {
  const last = rows.length - 1;
  const gap = rows.length > 36 ? 4 : 3;
  const labels: { index: number; text: string }[] = [];
  rows.forEach((row, index) => {
    if (index === 0 || index === last) labels.push({ index, text: monthName(row.month, true) });
    else if (row.month.endsWith("-01") && index >= gap && last - index >= gap) labels.push({ index, text: row.month.slice(0, 4) });
  });
  return labels;
}

function Chart({ rows }: { rows: readonly BugMonth[] }) {
  const slot = 100 / rows.length;
  const center = (index: number) => `${(index + 0.5) * slot}%`;
  const lineTicks = niceTicks(0, Math.max(1, ...rows.map((row) => row.openEnd)), 3);
  const lineMax = lineTicks.at(-1) || 1;
  const lineY = (value: number) => LINE.bottom - (value / lineMax) * (LINE.bottom - LINE.top);
  const barMax = Math.max(1, ...rows.map((row) => Math.max(row.opened, row.closed)));
  const barHeight = (value: number) => (value / barMax) * BARS.half;
  // Thin columns of a long history get no gap of their own.
  const bar = rows.length > 36 ? { inset: 0.1, width: 0.8 } : { inset: 0.2, width: 0.6 };
  const labels = axisLabels(rows);
  const last = rows.length - 1;
  const minWidth = Math.max(520, rows.length * 7);

  return (
    <figure className="m-0 min-w-0" data-checky-data={bugSummary(rows)}>
      {/* A long history scrolls inside this box, never the page. */}
      <div className="overflow-x-auto">
        <div className="flex" style={{ minWidth }}>
          <svg aria-hidden className="block shrink-0 overflow-visible" width={AXIS_WIDTH} height={HEIGHT}>
            {lineTicks.map((tick) => (
              <text key={tick} className="fill-muted-foreground text-[11px] tabular-nums" x={AXIS_WIDTH - 6} y={lineY(tick) + 3.5} textAnchor="end">
                {plainNumber(tick)}
              </text>
            ))}
            <text className="fill-muted-foreground text-[11px] tabular-nums" x={AXIS_WIDTH - 6} y={BARS.mid - BARS.half + 3.5} textAnchor="end">
              {plainNumber(barMax)}
            </text>
            <text className="fill-muted-foreground text-[11px] tabular-nums" x={AXIS_WIDTH - 6} y={BARS.mid + 3.5} textAnchor="end">
              0
            </text>
            <text className="fill-muted-foreground text-[11px] tabular-nums" x={AXIS_WIDTH - 6} y={BARS.mid + BARS.half + 3.5} textAnchor="end">
              {plainNumber(barMax)}
            </text>
          </svg>
          <svg className="block min-w-0 flex-1 overflow-visible" width="100%" height={HEIGHT} role="img" aria-label={bugAria(rows)}>
            {lineTicks.map((tick) => (
              <line key={tick} className="stroke-border" x1="0" x2="100%" y1={lineY(tick)} y2={lineY(tick)} />
            ))}
            <line className="stroke-border-strong" x1="0" x2="100%" y1={BARS.mid} y2={BARS.mid} />
            {rows.map((row, index) => (
              <g key={row.month}>
                <title>{monthWords(row)}</title>
                <rect className="fill-transparent" x={`${index * slot}%`} y={0} width={`${slot}%`} height={AXIS_Y - 10} />
                {row.opened > 0 ? <rect className={OPENED} x={`${(index + bar.inset) * slot}%`} y={BARS.mid - barHeight(row.opened)} width={`${bar.width * slot}%`} height={barHeight(row.opened)} /> : null}
                {row.closed > 0 ? <rect className={CLOSED} x={`${(index + bar.inset) * slot}%`} y={BARS.mid} width={`${bar.width * slot}%`} height={barHeight(row.closed)} /> : null}
              </g>
            ))}
            {rows.slice(1).map((row, index) => (
              <line key={row.month} className="stroke-chart-1" strokeWidth={2} strokeLinecap="round" x1={center(index)} x2={center(index + 1)} y1={lineY(rows[index]?.openEnd ?? 0)} y2={lineY(row.openEnd)} />
            ))}
            {rows.length <= 36 ? rows.map((row, index) => <circle key={row.month} className="fill-chart-1" cx={center(index)} cy={lineY(row.openEnd)} r={2.5} />) : null}
            {labels.map((label) => (
              <text
                key={label.index}
                className="fill-muted-foreground text-[11px] tabular-nums"
                x={label.index === 0 ? "0" : label.index === last ? "100%" : center(label.index)}
                y={AXIS_Y}
                textAnchor={label.index === 0 ? "start" : label.index === last ? "end" : "middle"}
              >
                {label.text}
              </text>
            ))}
          </svg>
        </div>
      </div>
    </figure>
  );
}

function Swatch({ className, children }: { className: string; children: string }) {
  return (
    <span className="flex items-center gap-1.5 whitespace-nowrap">
      <span aria-hidden className={className} />
      {children}
    </span>
  );
}

/** The panel at the end of the page "Insights". Nothing when the export holds no bug counts. */
export async function BugReports({ repo }: { repo: string }) {
  const notes = await getNotes(repo, "work.facts");
  const note = notes.find((entry) => entry.status !== "rejected" && entry.status !== "superseded");
  const bugs = note ? parseBugReports(note.payload) : null;
  if (!note || !bugs) return null;

  const recent = shownRows(bugs);
  const full = lastFullMonth(bugs);
  const median = lastMedian(bugs);
  const newest = bugs.rows.at(-1);
  const running = newest !== undefined && newest.month === bugs.lastMonth;
  const label = `"${bugs.label}"`;

  return (
    <Panel
      data-checky-target="bugs"
      data-checky-sources={note.id}
      title="Bug reports over time"
      description={bugs.total !== null ? `${reports(bugs.total)} with the label ${label}, by month` : `Issues with the label ${label}, by month`}
      info={`A bug report is an issue with the label ${label}. A report counts in the month it was opened and in the month it was closed. The line is the number of reports open at the end of each month. The median days to close is taken over the reports closed in a month, and only from 5 of them on.`}
      bodyClassName="gap-4"
    >
      {bugs.openNow !== null || full || median ? (
        <div className="flex flex-wrap gap-x-10 gap-y-4">
          {bugs.openNow !== null ? <Figure label="Open now" value={plainNumber(bugs.openNow)} hint={bugs.total !== null ? `of ${reports(bugs.total)}` : ""} /> : null}
          {full ? <Figure label={`Opened in ${monthName(full.month, true)}`} value={plainNumber(full.opened)} hint={`${plainNumber(full.closed)} closed`} /> : null}
          {median && median.medianDays !== null ? (
            <Figure label="Median days to close" value={plainNumber(Math.round(median.medianDays))} hint={`over ${reports(median.closed)} closed in ${monthName(median.month, true)}`} />
          ) : null}
        </div>
      ) : null}
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <Swatch className="h-0.5 w-3 rounded-full bg-chart-1">open at the end of the month</Swatch>
        <Swatch className="size-[11px] rounded-[2px] bg-warning-strong/75">opened in the month</Swatch>
        <Swatch className="size-[11px] rounded-[2px] bg-success/75">closed in the month</Swatch>
      </div>
      <Chart rows={recent} />
      <p className="text-xs text-muted-foreground">
        {bugs.rows.length > RECENT_MONTHS ? `The last ${RECENT_MONTHS} months. ` : ""}
        Opened bars point up, closed bars point down, on a scale of their own.
        {running ? ` ${monthName(newest.month, true)} is not over yet.` : ""}
      </p>
      {bugs.rows.length > RECENT_MONTHS ? (
        <Fold summary="Show the whole history" count={`${bugs.rows.length} months`}>
          <Chart rows={shownRows(bugs, true)} />
        </Fold>
      ) : null}
    </Panel>
  );
}
