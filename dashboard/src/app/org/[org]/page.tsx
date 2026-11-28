import { ArrowDown, ArrowUp } from "lucide-react";
import type { Metadata } from "next";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { DataTable, type Column } from "@/components/DataTable";
import { PageGrid } from "@/components/PageGrid";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { Tiles } from "@/components/Tiles";
import { ParamSelect } from "@/components/views/ParamSelect";
import { getManifest } from "@/lib/board";
import { TREND_METRICS } from "@/lib/drift";
import { formatCost, formatDate, formatDateTime, formatInt, shortCommit } from "@/lib/format";
import { findingHref, orgFindingsHref, orgHref, orgMapHref } from "@/lib/links";
import { getOrg } from "@/lib/org";
import { monthsBehind, newerThanRollup, newestHead, parseRepoSort, repoLines, sortOrgRepos, trendMetrics, type OrgRepoSort } from "@/lib/orgModel";
import { parsePersona } from "@/lib/persona";
import { firstParam } from "@/lib/snapshots";
import type { OrgDrift, OrgRepo } from "@/lib/types";

import { OrgTrend } from "./OrgTrend";
import { GithubOwner, NoRollup, linkedRepos, orgRef } from "./shared";

export async function generateMetadata(props: PageProps<"/org/[org]">): Promise<Metadata> {
  const { org } = await props.params;
  return { title: (await orgRef(org))?.display_name ?? org };
}

const METRIC_TITLES = new Map(TREND_METRICS.map((entry) => [entry.metric, entry.title]));
const metricTitle = (metric: string) => METRIC_TITLES.get(metric) ?? metric;

const STATUS_TEXT = { failed: "failed", missing: "not analysed yet" } as const;

interface Row extends OrgRepo {
  linked: boolean;
  /** When the repo's export was written again after the summary read it. */
  newer: string | null;
  /** Months its latest snapshot lies behind the newest one of the org. */
  behind: number | null;
}

/** "5 worse, 2 better" for the drift of a pair, "no change for better or worse" when it has only neutral items. */
function driftText(drift: OrgDrift): string {
  const worse = drift.directions.worse ?? 0;
  const better = drift.directions.better ?? 0;
  const parts = [worse > 0 ? `${formatInt(worse)} worse` : null, better > 0 ? `${formatInt(better)} better` : null].filter(Boolean);
  return parts.length > 0 ? parts.join(", ") : "no change for better or worse";
}

export default async function OrgOverviewPage(props: PageProps<"/org/[org]">) {
  const [{ org }, search] = await Promise.all([props.params, props.searchParams]);
  const [rollup, ref, linked] = await Promise.all([getOrg(org), orgRef(org), linkedRepos()]);
  const name = rollup?.display_name ?? ref?.display_name ?? org;
  if (!rollup) return <NoRollup title={name} org={org} name="Organisation" />;

  const persona = parsePersona(search.persona);
  const sort = parseRepoSort(firstParam(search.sort));
  const newest = newestHead(rollup.repos);
  // The manifests are in the file cache of every repo page, so asking each one for its stamp is cheap.
  const manifests = await Promise.all(rollup.repos.map((repo) => (linked.has(repo.name) ? getManifest(repo.name) : Promise.resolve(null))));
  const rows: Row[] = sortOrgRepos(
    rollup.repos.map((repo, index) => {
      const current = manifests[index]?.generated_at ?? null;
      return { ...repo, linked: linked.has(repo.name), newer: newerThanRollup(repo, current) ? current : null, behind: monthsBehind(repo.head?.date, newest) };
    }),
    sort,
  );
  const stale = rows.filter((row) => row.newer !== null);
  const capped = rows.some((row) => row.findings.at_cap.length > 0);
  const { totals } = rollup;
  const withoutData = rows.filter((row) => row.status !== "ok").length;
  const measured = rows.filter((row) => row.status === "ok" && repoLines(row) > 0).length;

  const metrics = trendMetrics(rollup.repos, TREND_METRICS.map((entry) => entry.metric));
  const wanted = firstParam(search.metric) ?? "";
  // The picker's "no param" entry stands for the default metric, so a clean address shows lines of code.
  const defaultMetric = metrics.includes("repo.loc") ? "repo.loc" : (metrics[0] ?? "");
  const metric = metrics.includes(wanted) ? wanted : defaultMetric;
  const sum = (pick: (row: Row) => number) => rows.reduce((total, row) => total + pick(row), 0);

  // One date for the whole column when every pair starts on the same day, else a date in every cell.
  const driftFrom = [...new Set(rows.flatMap((row) => (row.drift ? [formatDate(row.drift.from_date)] : [])))];
  const sharedFrom = driftFrom.length === 1 ? driftFrom[0] : null;

  const sortHeader = (id: OrgRepoSort, label: string, numeric = true) => {
    const active = sort === id;
    const Icon = numeric ? ArrowDown : ArrowUp;
    return (
      <AppLink
        href={`${orgHref(org)}?${new URLSearchParams({ ...(id === "used" ? {} : { sort: id }), ...(wanted ? { metric: wanted } : {}) }).toString()}`.replace(/\?$/, "")}
        scroll={false}
        className={`inline-flex items-center gap-1 no-underline hover:text-primary ${active ? "font-semibold text-foreground" : "text-muted-foreground"}`}
        title={active ? undefined : `Sort by ${label.toLowerCase()}`}
      >
        {label}
        <Icon className={`size-3.5 ${active ? "" : "opacity-0"}`} aria-hidden="true" />
      </AppLink>
    );
  };
  const ariaSort = (id: OrgRepoSort, numeric = true) => (sort === id ? (numeric ? "descending" : "ascending") : "none") as "descending" | "ascending" | "none";

  const ok = (row: Row) => row.status === "ok";
  const columns: Column<Row>[] = [
    {
      id: "repo",
      header: sortHeader("name", "Repository", false),
      sort: ariaSort("name", false),
      className: "min-w-[11rem] max-w-[15rem]",
      cell: (row) => (
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
            {row.linked ? (
              <AppLink href={`/${row.name}`} className="min-w-0 truncate font-medium text-primary hover:underline" title={row.display_name}>
                {row.display_name}
              </AppLink>
            ) : (
              <span className="min-w-0 truncate font-medium" title={row.display_name}>
                {row.display_name}
              </span>
            )}
            {row.status !== "ok" ? <Chip tone={row.status === "failed" ? "danger" : "neutral"}>{STATUS_TEXT[row.status]}</Chip> : null}
            {row.newer ? (
              <Chip tone="warning" title={`The summary read the export of ${formatDateTime(row.source_generated_at)}. The repository was exported again at ${formatDateTime(row.newer)}.`}>
                newer export of {formatDate(row.newer)}
              </Chip>
            ) : null}
          </span>
          {row.github ? <span className="truncate font-mono text-xs text-muted-foreground" title={row.github}>{row.github.replace(/^https?:\/\/(www\.)?github\.com\//, "")}</span> : null}
          {!ok(row) ? (
            <span className="text-xs text-muted-foreground [overflow-wrap:anywhere]">
              {row.status === "failed" ? (row.error ?? "The summary could not read this repository.") : "The repository has not been analysed yet."}
            </span>
          ) : null}
        </div>
      ),
      footer: "All repositories",
    },
    {
      id: "first",
      header: persona === "newcomer" ? "Know first" : "Fix first",
      className: "max-w-[14rem] min-w-[10rem]",
      cell: (row) => {
        const top = row.top_findings[0];
        if (!top) return ok(row) ? <span className="text-faint">no ranked finding</span> : null;
        const title = top.title || top.key || top.id;
        return row.linked ? (
          <AppLink href={findingHref(row.name, top.id)} className="block truncate text-foreground no-underline hover:text-primary hover:underline" title={title}>
            {title}
          </AppLink>
        ) : (
          <span className="block truncate" title={title}>
            {title}
          </span>
        );
      },
    },
    {
      id: "head",
      header: "Latest snapshot",
      nowrap: true,
      cell: (row) =>
        row.head ? (
          <span className="flex flex-col gap-0.5">
            <span className="tabular-nums">{formatDate(row.head.date)}</span>
            <span className="font-mono text-xs text-muted-foreground">{shortCommit(row.head.commit)}</span>
            {row.behind ? <span className="text-xs whitespace-normal text-muted-foreground">{row.behind} months older than the newest</span> : null}
          </span>
        ) : null,
    },
    {
      id: "findings",
      header: sortHeader("findings", "Findings"),
      sort: ariaSort("findings"),
      numeric: true,
      cell: (row) =>
        ok(row) ? (
          <AppLink
            href={orgFindingsHref(org, { repo: row.name })}
            className="text-primary no-underline hover:underline"
            title={row.findings.at_cap.length > 0 ? `At least: ${row.findings.at_cap.join(", ")} stopped at the limit of findings per snapshot` : undefined}
          >
            {row.findings.at_cap.length > 0 ? "at least " : ""}
            {formatInt(row.findings.ranked)}
          </AppLink>
        ) : null,
      footer: `${capped ? "at least " : ""}${formatInt(totals.ranked)}`,
    },
    {
      id: "drift",
      header: sharedFrom ? `Since ${sharedFrom}` : "Drift",
      nowrap: true,
      cell: (row) =>
        row.drift && ok(row) ? (
          <span className="flex flex-col gap-0.5">
            {row.linked ? (
              <AppLink href={`/${row.name}/drift?${new URLSearchParams({ pair: row.drift.pair }).toString()}`} className="text-primary no-underline hover:underline">
                {driftText(row.drift)}
              </AppLink>
            ) : (
              <span>{driftText(row.drift)}</span>
            )}
            {sharedFrom ? null : <span className="text-xs text-muted-foreground tabular-nums">since {formatDate(row.drift.from_date)}</span>}
          </span>
        ) : null,
    },
    {
      id: "lines",
      header: sortHeader("lines", "Lines"),
      sort: ariaSort("lines"),
      numeric: true,
      cell: (row) => (ok(row) ? repoLines(row) > 0 ? formatInt(repoLines(row)) : <span className="text-faint">not measured</span> : null),
      footer: measured > 0 ? formatInt(totals.loc) : <span className="font-normal text-faint">not measured</span>,
    },
    {
      id: "uses",
      header: "Uses",
      numeric: true,
      cell: (row) => (ok(row) ? row.links.depends_on : null),
      footer: formatInt(sum((row) => row.links.depends_on)),
    },
    {
      id: "used",
      header: sortHeader("used", "Used by"),
      sort: ariaSort("used"),
      numeric: true,
      cell: (row) => (ok(row) ? row.links.used_by : null),
      footer: formatInt(sum((row) => row.links.used_by)),
    },
    {
      id: "cost",
      header: "Cost",
      numeric: true,
      cell: (row) => (ok(row) ? formatCost(row.usage.cost_usd) : null),
      footer: formatCost(totals.cost_usd),
    },
  ];

  const sortedBy: Record<OrgRepoSort, string> = {
    used: "Sorted by how many repositories use each one, then by findings",
    findings: "Sorted by ranked findings",
    lines: "Sorted by lines of code",
    name: "Sorted by name",
  };

  return (
    <PageGrid>
      <PageHeader
        eyebrow="Organisation"
        title={name}
        description={
          totals.repos === 1
            ? "One repository, analysed on its own. Ranks and scores hold within it."
            : `${formatInt(totals.repos)} repositories, each analysed on its own. Ranks and scores hold within one repository.`
        }
        meta={
          <>
            <GithubOwner github={rollup.github} />
            {rollup.generated_at ? <span>summary updated {formatDateTime(rollup.generated_at)}</span> : null}
          </>
        }
      />

      <Tiles
        items={[
          {
            label: "Repositories",
            value: formatInt(totals.repos),
            hint: withoutData > 0 ? `${formatInt(withoutData)} without data` : "all read",
          },
          {
            label: "Findings",
            value: `${capped ? "at least " : ""}${formatInt(totals.ranked)}`,
            hint: "ranked, latest snapshot",
            info: "The ranked findings of every repository added up. Each repository is ranked on its own, so a score says how urgent a finding is within its repository, not across them.",
          },
          {
            label: "Links between repositories",
            value: formatInt(totals.edges),
            hint: <AppLink href={orgMapHref(org)} className="text-primary no-underline hover:underline">Show the map</AppLink>,
            info: "One repository uses another: a reference to its code or a declared dependency on its package. One link per pair and kind.",
          },
          measured === 0
            ? { label: "Lines", value: "not measured", hint: "no repository has a count of lines" }
            : {
                label: "Lines",
                value: formatInt(totals.loc),
                hint: measured < totals.repos ? `of code in ${formatInt(measured)} of ${formatInt(totals.repos)} repositories` : "of code, latest snapshot",
              },
          { label: "Cost", value: formatCost(totals.cost_usd), info: "What the analysis of all repositories cost in model tokens, added up from their exports." },
        ]}
      />

      <Panel
        title="Repositories"
        description={
          stale.length > 0
            ? `${sortedBy[sort]}. ${stale.length === 1 ? "One repository was" : `${stale.length} repositories were`} exported again after this summary, so its numbers may be older.`
            : `${sortedBy[sort]}. Numbers of the latest snapshot of each.`
        }
        flush
      >
        <div className="overflow-x-auto">
          <DataTable columns={columns} rows={rows} rowKey={(row) => row.name} empty="The summary names no repository." />
        </div>
      </Panel>

      <Panel
        title="Over time"
        description={metric ? `${metricTitle(metric)} per repository at every snapshot` : "Repository metrics per snapshot"}
        actions={
          metrics.length > 1 ? (
            <ParamSelect
              param="metric"
              label="Metric"
              value={metric === defaultMetric ? "" : metric}
              allLabel={metricTitle(defaultMetric)}
              options={metrics.filter((value) => value !== defaultMetric).map((value) => ({ value, label: metricTitle(value) }))}
            />
          ) : undefined
        }
      >
        {metric ? (
          <OrgTrend repos={rollup.repos} metric={metric} title={metricTitle(metric)} linked={linked} />
        ) : (
          <p className="text-[13px] text-muted-foreground">No repository has a repository metric per snapshot, so there is no history to draw.</p>
        )}
      </Panel>
    </PageGrid>
  );
}
