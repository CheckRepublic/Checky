import { AppLink } from "@/components/AppLink";
import { Fold } from "@/components/Fold";
import { compact, relativeChange, timeDomain, timeX, valueTicks, type TimeDomain } from "@/components/views/timeScale";
import { formatNumber } from "@/components/views/values";
import { formatDate } from "@/lib/format";
import type { OrgRepo, OrgTrendSeries } from "@/lib/types";

interface OrgTrendProps {
  repos: readonly OrgRepo[];
  metric: string;
  /** Name of the metric for captions. */
  title: string;
  /** Repos with a page of their own. Another member is named without a link. */
  linked: ReadonlySet<string>;
}

// The size of the drift page's charts, so a small multiple reads the same on both pages.
const SIZE = { width: 300, height: 150 };
const MARGIN = { top: 12, right: 14, bottom: 24, left: 44 };
const PLOT = { width: SIZE.width - MARGIN.left - MARGIN.right, height: SIZE.height - MARGIN.top - MARGIN.bottom };

function Chart({ repo, series, domain, title }: { repo: OrgRepo; series: OrgTrendSeries; domain: TimeDomain; title: string }) {
  const first = series.points[0];
  const last = series.points.at(-1);
  if (!first || !last) return null;
  const values = series.points.map((point) => point.value);
  const { ticks, min: yMin, max: yMax } = valueTicks(Math.min(...values), Math.max(...values));
  const y = (value: number) => MARGIN.top + PLOT.height - ((value - yMin) / (yMax - yMin || 1)) * PLOT.height;
  const at = (point: OrgTrendSeries["points"][number]) => ({ cx: timeX(domain, Date.parse(point.date), MARGIN.left, PLOT.width), cy: y(point.value) });
  const path = series.points.map((point, index) => `${index === 0 ? "M" : "L"}${at(point).cx.toFixed(1)},${at(point).cy.toFixed(1)}`).join(" ");
  const bottom = MARGIN.top + PLOT.height;

  return (
    <svg
      className="block h-auto w-full overflow-visible"
      viewBox={`0 0 ${SIZE.width} ${SIZE.height}`}
      role="img"
      aria-label={`${title} of ${repo.display_name} at ${series.points.length} snapshots from ${formatDate(first.date)} to ${formatDate(last.date)}`}
    >
      {ticks.map((tick) => (
        <g key={tick}>
          <line className="stroke-border" x1={MARGIN.left} x2={SIZE.width - MARGIN.right} y1={y(tick)} y2={y(tick)} />
          <text className="fill-muted-foreground text-[11px] tabular-nums" x={MARGIN.left - 7} y={y(tick) + 3.5} textAnchor="end">
            {compact(tick)}
          </text>
        </g>
      ))}
      {domain.years.map((year) => {
        const position = timeX(domain, Date.UTC(year, 0, 1), MARGIN.left, PLOT.width);
        return (
          <g key={year}>
            <line className="stroke-border-strong" x1={position} x2={position} y1={bottom} y2={bottom + 4} />
            <text className="fill-muted-foreground text-[11px] tabular-nums" x={position} y={bottom + 14} textAnchor="middle">
              {year}
            </text>
          </g>
        );
      })}
      {series.points.length > 1 ? <path className="fill-none stroke-chart-1 [stroke-linecap:round] [stroke-linejoin:round] [stroke-width:2]" d={path} /> : null}
      {series.points.map((point) => (
        <circle key={`${point.label}:${point.date}`} className={point.key ? "fill-chart-1 stroke-card [stroke-width:2]" : "fill-chart-1"} {...at(point)} r={point.key ? 4 : 2.5} />
      ))}
      {series.points.map((point) => (
        <circle key={`hit:${point.label}:${point.date}`} className="fill-transparent hover:fill-chart-1/20" {...at(point)} r={9}>
          <title>{`${point.label} (${formatDate(point.date)}): ${formatNumber(point.value)}`}</title>
        </circle>
      ))}
    </svg>
  );
}

/**
 * One metric of every member repo over time: one small chart per repo on a shared time axis, in the one
 * data hue (docs/adr/0106). Each chart has its own value scale, because the repos of one org differ in
 * size by orders of magnitude and a shared scale would flatten the small ones into a line at zero.
 * Repos without a series get no empty tile: they are named in one line under the charts.
 */
export function OrgTrend({ repos, metric, title, linked }: OrgTrendProps) {
  const seriesOf = (repo: OrgRepo) => repo.trend.find((entry) => entry.metric === metric && entry.points.length > 0);
  const domain = timeDomain(repos.flatMap((repo) => seriesOf(repo)?.points.map((point) => Date.parse(point.date)) ?? []));
  if (!domain) return <p className="text-[13px] text-muted-foreground">No repository has a value of {title.toLowerCase()} per snapshot, so there is no history to draw.</p>;
  const rows = repos.flatMap((repo) => (seriesOf(repo)?.points ?? []).map((point) => ({ repo, point })));
  const drawn = repos.filter((repo) => seriesOf(repo));
  const without = repos.filter((repo) => !seriesOf(repo));

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,13rem),1fr))] gap-x-6 gap-y-5">
        {drawn.map((repo) => {
          const series = seriesOf(repo);
          const first = series?.points[0];
          const last = series?.points.at(-1);
          if (!series || !first || !last) return null;
          return (
            <figure key={repo.name} className="m-0 flex min-w-0 flex-col gap-1">
              <figcaption className="flex flex-wrap items-baseline gap-x-2">
                {linked.has(repo.name) ? (
                  <AppLink href={`/${repo.name}`} className="basis-full truncate text-[13px] text-primary no-underline hover:underline" title={repo.display_name}>
                    {repo.display_name}
                  </AppLink>
                ) : (
                  <span className="basis-full truncate text-[13px] text-muted-foreground" title={repo.display_name}>
                    {repo.display_name}
                  </span>
                )}
                <span className="text-lg font-semibold text-foreground tabular-nums">{formatNumber(last.value)}</span>
                <span className="text-xs text-muted-foreground" title={`${formatNumber(first.value)} at ${first.label}, ${formatNumber(last.value)} at ${last.label}`}>
                  {relativeChange(first.value, last.value)} since {formatDate(first.date)}
                </span>
              </figcaption>
              <Chart repo={repo} series={series} domain={domain} title={title} />
            </figure>
          );
        })}
      </div>
      {without.length > 0 ? (
        <p className="text-[13px] text-muted-foreground">
          No {title.toLowerCase()} per snapshot:{" "}
          {without.map((repo, index) => (
            <span key={repo.name}>
              {index > 0 ? ", " : null}
              {repo.display_name}
              {repo.status !== "ok" ? <span className="text-faint"> ({repo.status === "failed" ? "failed" : "not analysed yet"})</span> : null}
            </span>
          ))}
        </p>
      ) : null}
      <p className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted-foreground [&>span]:inline-flex [&>span]:items-center [&>span]:gap-2">
        <span>
          <i className="block size-2 rounded-full bg-chart-1" />
          full snapshot
        </span>
        <span>
          <i className="mx-0.5 block size-1.5 rounded-full bg-chart-1" />
          quarterly, metrics only
        </span>
        <span>Shared time axis, each chart on its own scale</span>
      </p>
      <Fold summary="Show the data" count={rows.length} className="text-[13px]" contentClassName="mt-2">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse [&_td]:border-b [&_td]:border-border [&_td]:py-1.5 [&_td]:pr-4 [&_td]:whitespace-nowrap [&_th]:border-b [&_th]:border-border [&_th]:py-1.5 [&_th]:pr-4 [&_th]:text-left [&_th]:text-xs [&_th]:font-medium [&_th]:whitespace-nowrap [&_th]:text-muted-foreground">
            <thead>
              <tr>
                <th>Repository</th>
                <th>Snapshot</th>
                <th>Date</th>
                <th className="text-right!">{title}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(({ repo, point }) => (
                <tr key={`${repo.name}:${point.label}:${point.date}`}>
                  <td>{repo.display_name}</td>
                  <td className="font-mono">{point.label}</td>
                  <td className="tabular-nums">{formatDate(point.date)}</td>
                  <td className="text-right tabular-nums">{formatNumber(point.value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Fold>
    </div>
  );
}
