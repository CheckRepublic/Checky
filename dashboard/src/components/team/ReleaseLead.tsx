import { Fold } from "@/components/Fold";
import { Panel } from "@/components/Panel";
import { statValue } from "@/components/Tiles";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { niceTicks } from "@/components/views/values";
import { getNotes } from "@/lib/board";
import { formatInt } from "@/lib/format";
import { chartData, chartLabel, formatDays, lastFull, lastSentence, pickFlowFacts, releaseWord, rowTooltip, toReleaseLead, unreleasedSentence, type ReleaseLead as Lead, type ReleaseRow } from "@/lib/releaseLead";
import { formatQuarter, quarterYear } from "@/lib/reviewDepth";

// Drawn at its own size, never stretched, so the 11px labels stay 11px. A long history scrolls inside the card.
const BAND = 44;
const MARGIN = { top: 14, right: 10, bottom: 40, left: 58 }; // left: room for the row label "releases" under the axis
const PLOT_HEIGHT = 150;
const TICK = "fill-muted-foreground text-[11px] tabular-nums";

function Figure({ label, value, hint, title }: { label: string; value: string; hint?: string; title?: string }) {
  return (
    <dl className="flex min-w-0 flex-col gap-0.5" title={title}>
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className={statValue}>{value}</dd>
      {hint ? <dd className="text-sm text-muted-foreground">{hint}</dd> : null}
    </dl>
  );
}

/** One column per quarter of the merge: the median days to the first release, the 90th percentile as a thin mark, the releases of the quarter under it. */
function LeadChart({ rows }: { rows: readonly ReleaseRow[] }) {
  const top = Math.max(0, ...rows.flatMap((row) => [row.medianDays ?? 0, row.p90Days ?? 0]));
  const ticks = niceTicks(0, top || 1, 3);
  const yMax = ticks.at(-1) || 1;
  const width = MARGIN.left + rows.length * BAND + MARGIN.right;
  const height = MARGIN.top + PLOT_HEIGHT + MARGIN.bottom;
  const bottom = MARGIN.top + PLOT_HEIGHT;
  const y = (value: number) => bottom - (value / yMax) * PLOT_HEIGHT;
  const center = (index: number) => MARGIN.left + (index + 0.5) * BAND;

  const years = new Map<number, number[]>();
  rows.forEach((row, index) => {
    const year = quarterYear(row.quarter);
    if (year !== null) years.set(year, [...(years.get(year) ?? []), index]);
  });

  return (
    <figure className="m-0 flex min-w-0 flex-col gap-1" data-checky-data={chartData(rows)}>
      <figcaption className="text-[13px] text-muted-foreground">Median days from merge to the first release, per quarter of the merge</figcaption>
      <div className="overflow-x-auto">
        <svg className="block shrink-0 overflow-visible" width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={chartLabel(rows)}>
          {ticks.map((tick) => (
            <g key={tick}>
              <line className="stroke-border" x1={MARGIN.left} x2={width - MARGIN.right} y1={y(tick)} y2={y(tick)} />
              <text className={TICK} x={MARGIN.left - 7} y={y(tick) + 3.5} textAnchor="end">
                {formatInt(tick)}
              </text>
            </g>
          ))}
          <text className={TICK} x={MARGIN.left - 7} y={bottom + 15} textAnchor="end">
            releases
          </text>
          {[...years].map(([year, indexes], position) => {
            const start = indexes[0] ?? 0;
            const end = indexes.at(-1) ?? start;
            const edge = MARGIN.left + start * BAND;
            return (
              <g key={year}>
                {position > 0 ? <line className="stroke-border-strong" x1={edge} x2={edge} y1={bottom} y2={bottom + 34} /> : null}
                <text className={TICK} x={(center(start) + center(end)) / 2} y={bottom + 33} textAnchor="middle">
                  {year}
                </text>
              </g>
            );
          })}
          {rows.map((row, index) => {
            const x = center(index);
            return (
              <g key={row.quarter}>
                {row.medianDays !== null ? (
                  <rect
                    className={row.partial ? "fill-chart-1/15 stroke-chart-1 [stroke-dasharray:3_2]" : "fill-chart-1"}
                    x={x - BAND * 0.3}
                    y={y(row.medianDays)}
                    width={BAND * 0.6}
                    height={Math.max(0, bottom - y(row.medianDays))}
                    rx={1.5}
                  />
                ) : null}
                {row.p90Days !== null && row.medianDays !== null && row.p90Days > row.medianDays ? (
                  <g className={`stroke-chart-1 [stroke-width:1.25] ${row.partial ? "[stroke-dasharray:2_2]" : ""}`}>
                    <line x1={x} x2={x} y1={y(row.medianDays)} y2={y(row.p90Days)} />
                    <line x1={x - 6} x2={x + 6} y1={y(row.p90Days)} y2={y(row.p90Days)} />
                  </g>
                ) : null}
                <text className={row.releases > 0 ? "fill-foreground text-[11px] tabular-nums" : TICK} x={x} y={bottom + 15} textAnchor="middle">
                  {formatInt(row.releases)}
                </text>
              </g>
            );
          })}
          {rows.map((row, index) => (
            <rect key={`hit:${row.quarter}`} className="fill-transparent hover:fill-chart-1/10" x={MARGIN.left + index * BAND} y={MARGIN.top} width={BAND} height={PLOT_HEIGHT + 20}>
              <title>{rowTooltip(row)}</title>
            </rect>
          ))}
        </svg>
      </div>
    </figure>
  );
}

function Legend({ partial }: { partial: boolean }) {
  return (
    <p className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-xs text-muted-foreground">
      <span className="inline-flex items-center gap-1.5">
        <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
          <rect className="fill-chart-1" x="1" y="1" width="8" height="8" rx="1" />
        </svg>
        median
      </span>
      <span className="inline-flex items-center gap-1.5">
        <svg width="12" height="10" viewBox="0 0 12 10" aria-hidden="true">
          <line className="stroke-chart-1 [stroke-width:1.25]" x1="6" x2="6" y1="2" y2="10" />
          <line className="stroke-chart-1 [stroke-width:1.25]" x1="1" x2="11" y1="2" y2="2" />
        </svg>
        90th percentile
      </span>
      {partial ? (
        <span className="inline-flex items-center gap-1.5">
          <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
            <rect className="fill-chart-1/15 stroke-chart-1 [stroke-dasharray:3_2]" x="1" y="1" width="8" height="8" rx="1" />
          </svg>
          a quarter that is not over
        </span>
      ) : null}
      <span>Point at a quarter for its values.</span>
    </p>
  );
}

function DataFold({ rows }: { rows: readonly ReleaseRow[] }) {
  const none = <span className="text-faint">none</span>;
  return (
    <Fold summary="Every quarter as numbers" count={rows.length} className="text-[13px]" contentClassName="mt-2">
      <div className="overflow-x-auto">
        <Table className="text-[13px]">
          <TableHeader>
            <TableRow>
              <TableHead scope="col" className="pl-0">
                Quarter of the merge
              </TableHead>
              <TableHead scope="col" className="text-right">
                Released changes
              </TableHead>
              <TableHead scope="col" className="text-right">
                Median
              </TableHead>
              <TableHead scope="col" className="text-right">
                90th percentile
              </TableHead>
              <TableHead scope="col" className="text-right last:pr-0">
                Releases published
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((row) => (
              <TableRow key={row.quarter}>
                <TableCell className="pl-0 tabular-nums">
                  {formatQuarter(row.quarter)}
                  {row.partial ? <span className="text-faint"> · partial</span> : null}
                </TableCell>
                <TableCell className="text-right tabular-nums">{formatInt(row.changes)}</TableCell>
                <TableCell className="text-right tabular-nums">{row.medianDays === null ? none : formatDays(row.medianDays)}</TableCell>
                <TableCell className="text-right tabular-nums">{row.p90Days === null ? none : formatDays(row.p90Days)}</TableCell>
                <TableCell className="text-right tabular-nums last:pr-0">{formatInt(row.releases)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </Fold>
  );
}

function ReleaseLeadPanel({ lead }: { lead: Lead }) {
  const full = lastFull(lead.rows);
  const drawn = lead.rows.some((row) => row.medianDays !== null);
  const newest = lastSentence(lead.last);
  return (
    <Panel
      id="release-lead"
      title="From merge to release"
      description={`Days from the merge of a change to its first release, ${releaseWord(lead.releases)} in all`}
      info="Per quarter of the merge: the days from the merge of a pull request to the date of the first release that contains it. The bar is the median, the thin mark the 90th percentile, the number under it the releases published in that quarter. A change whose release is not known is left out of the days."
      data-checky-sources={lead.note.id}
    >
      <div className="flex flex-wrap gap-x-10 gap-y-4">
        {full && full.medianDays !== null ? (
          <>
            <Figure label={`Median days to release, ${formatQuarter(full.quarter)}`} value={formatDays(full.medianDays)} hint={full.p90Days !== null ? `90th percentile ${formatDays(full.p90Days)}` : undefined} />
            <Figure label={`Releases in ${formatQuarter(full.quarter)}`} value={formatInt(full.releases)} hint={`${formatInt(full.changes)} merged ${full.changes === 1 ? "change" : "changes"} released`} />
          </>
        ) : null}
        {lead.unreleased !== null ? (
          <Figure
            label="Not in a release yet"
            value={formatInt(lead.unreleased)}
            hint={[lead.unreleased === 0 ? unreleasedSentence(0) : `merged ${lead.unreleased === 1 ? "change" : "changes"}`, newest].filter(Boolean).join("; ")}
            title={unreleasedSentence(lead.unreleased)}
          />
        ) : null}
      </div>
      {drawn ? (
        <>
          <LeadChart rows={lead.rows} />
          <div className="flex flex-col gap-3 border-t border-border pt-3">
            <Legend partial={lead.rows.some((row) => row.partial && row.medianDays !== null)} />
            <DataFold rows={lead.rows} />
          </div>
        </>
      ) : null}
    </Panel>
  );
}

/** "From merge to release" on the Team page, from the release part of the flow.facts note. Nothing when the note or the part is missing. */
export async function ReleaseLead({ repo }: { repo: string }) {
  const lead = toReleaseLead(pickFlowFacts(await getNotes(repo, "flow.facts")));
  return lead ? <ReleaseLeadPanel lead={lead} /> : null;
}
