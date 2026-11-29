import { AppLink } from "@/components/AppLink";
import { DataTable, type Column } from "@/components/DataTable";
import type { ApiTrend as Trend, ModuleGrowth } from "@/lib/apiModules";
import { joinClauses, seriesSummary, topList } from "@/lib/chartSummary";
import { sourcesAttr } from "@/lib/checkySources";
import { formatInt } from "@/lib/format";
import { moduleHref } from "@/lib/links";

import { dayDate, monthDate } from "./shared";

const SIZE = { width: 320, height: 118 };
const MARGIN = { top: 18, right: 10, bottom: 20, left: 10 };
const PLOT = { width: SIZE.width - MARGIN.left - MARGIN.right, height: SIZE.height - MARGIN.top - MARGIN.bottom };

const signed = (value: number) => `${value > 0 ? "+" : ""}${formatInt(value)}`;

/** The endpoint count at every key snapshot with a list of endpoints, and the modules that gained most between the first and the newest. */
export function ApiTrend({ repo, trend }: { repo: string; trend: Trend }) {
  const { points, growth } = trend;
  const first = points[0];
  const last = points.at(-1);
  if (!first || !last || points.length < 2) return null;

  const times = points.map((point) => Date.parse(point.date));
  const t0 = Math.min(...times);
  const t1 = Math.max(...times);
  const high = Math.max(1, ...points.map((point) => point.endpoints));
  const x = (time: number) => (t1 === t0 ? MARGIN.left + PLOT.width / 2 : MARGIN.left + ((time - t0) / (t1 - t0)) * PLOT.width);
  // From zero, so the growth reads at its true size.
  const y = (value: number) => MARGIN.top + PLOT.height - (value / high) * PLOT.height;
  const at = points.map((point) => ({ point, cx: x(Date.parse(point.date)), cy: y(point.endpoints) }));
  const path = at.map((entry, index) => `${index === 0 ? "M" : "L"}${entry.cx.toFixed(1)},${entry.cy.toFixed(1)}`).join(" ");
  const bottom = MARGIN.top + PLOT.height;
  const from = dayDate(first.date);
  const to = dayDate(last.date);
  // Month names as column heads, the day only when both fall into one month.
  const [fromHead, toHead] = monthDate(first.date) === monthDate(last.date) ? [from, to] : [monthDate(first.date), monthDate(last.date)];

  const label = `Endpoints at ${points.length} snapshots: ${formatInt(first.endpoints)} on ${from}, ${formatInt(last.endpoints)} on ${to}`;
  const data = joinClauses([
    seriesSummary(
      "Endpoints",
      points.map((point) => ({ at: dayDate(point.date), value: point.endpoints })),
      formatInt,
    ),
    growth.length > 0 ? `most new endpoints since ${from}: ${topList(growth.map((row) => ({ name: row.name, value: row.difference })), 3, signed)}` : "",
  ]);

  const columns: Column<ModuleGrowth>[] = [
    {
      id: "module",
      header: "Module",
      cell: (row) =>
        row.key === "" ? (
          <span className="text-muted-foreground">{row.name}</span>
        ) : (
          <AppLink href={moduleHref(repo, row.key)} className="font-mono text-xs [overflow-wrap:anywhere]">
            {row.name}
          </AppLink>
        ),
    },
    { id: "before", header: fromHead, numeric: true, cell: (row) => formatInt(row.before) },
    { id: "now", header: toHead, numeric: true, cell: (row) => formatInt(row.now) },
    { id: "difference", header: "Change", numeric: true, cell: (row) => <span className="font-semibold text-foreground">{signed(row.difference)}</span> },
  ];

  return (
    <div className="grid min-w-0 gap-x-6 gap-y-3 mb-3 border-b border-border pb-4 md:grid-cols-2" data-checky-data={data} data-checky-sources={sourcesAttr(last.id, first.id)}>
      <figure className="m-0 flex min-w-0 flex-col gap-1 px-5 md:pr-0">
        <figcaption className="flex flex-wrap items-baseline gap-x-2">
          <span className="basis-full text-[13px] text-muted-foreground">Endpoints at each key snapshot</span>
          <span className="text-lg font-semibold text-foreground tabular-nums">{formatInt(last.endpoints)}</span>
          <span className="text-xs text-muted-foreground">
            {signed(last.endpoints - first.endpoints)} since {from}
          </span>
        </figcaption>
        <svg className="block h-auto w-full max-w-[420px] overflow-visible" viewBox={`0 0 ${SIZE.width} ${SIZE.height}`} role="img" aria-label={label}>
          <line className="stroke-border" x1={MARGIN.left} x2={SIZE.width - MARGIN.right} y1={bottom} y2={bottom} />
          <path d={path} className="fill-none stroke-chart-1" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          {at.map(({ point, cx, cy }) => (
            <circle key={point.frame} cx={cx} cy={cy} r={3} className="fill-chart-1 stroke-card" strokeWidth={1.5}>
              <title>{`${formatInt(point.endpoints)} endpoints on ${dayDate(point.date)}`}</title>
            </circle>
          ))}
          <text className="fill-foreground text-[11px] font-semibold tabular-nums" x={at[0]!.cx} y={at[0]!.cy - 7} textAnchor="start">
            {formatInt(first.endpoints)}
          </text>
          <text className="fill-foreground text-[11px] font-semibold tabular-nums" x={at.at(-1)!.cx} y={at.at(-1)!.cy - 7} textAnchor="end">
            {formatInt(last.endpoints)}
          </text>
          <text className="fill-muted-foreground text-[11px] tabular-nums" x={MARGIN.left} y={SIZE.height - 4} textAnchor="start">
            {from}
          </text>
          <text className="fill-muted-foreground text-[11px] tabular-nums" x={SIZE.width - MARGIN.right} y={SIZE.height - 4} textAnchor="end">
            {to}
          </text>
        </svg>
      </figure>
      {growth.length > 0 ? (
        <DataTable columns={columns} rows={growth} rowKey={(row) => row.key || "(outside)"} caption={`Most new endpoints by module, ${from} to ${to}`} />
      ) : (
        <p className="self-center px-5 text-[13px] text-muted-foreground md:pl-0">No module gained endpoints between {from} and {to}.</p>
      )}
    </div>
  );
}
