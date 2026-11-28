import { X } from "lucide-react";
import type { Metadata } from "next";
import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { DataTable, type Column } from "@/components/DataTable";
import { EmptyState } from "@/components/EmptyState";
import { Fold } from "@/components/Fold";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { Segmented } from "@/components/Segmented";
import { Button } from "@/components/ui/button";
import { FilterSidebar, type FilterGroup } from "@/components/views/FilterSidebar";
import { ParamSelect } from "@/components/views/ParamSelect";
import { formatInt } from "@/lib/format";
import { findingFromOrgHref, findingsHref, orgFindingsHref, type OrgFindingsParams } from "@/lib/links";
import { getOrg } from "@/lib/org";
import {
  ORG_FINDING_FILTERS,
  countValues,
  detectorsAtCap,
  filterFindings,
  interleaveFindings,
  orderRepoBlocks,
  type OrgFindingFilter,
  type OrgFindingRow,
} from "@/lib/orgModel";
import { formatScore, scoreBand } from "@/lib/scoreBand";
import { firstParam } from "@/lib/snapshots";
import type { OrgRepo } from "@/lib/types";
import { cn } from "@/lib/utils";

import { NoRollup, linkedRepos, orgRef } from "../shared";

export async function generateMetadata(props: PageProps<"/org/[org]/findings">): Promise<Metadata> {
  const { org } = await props.params;
  const ref = await orgRef(org);
  return { title: `Findings · ${ref?.display_name ?? org}` };
}

const LABELS: Record<OrgFindingFilter, string> = { repo: "Repository", detector: "Detector", category: "Category" };

const TIPS: Record<OrgFindingFilter, ReactNode> = {
  repo: "The repository the finding was found in. Each one is ranked on its own.",
  detector: "The deterministic check that found it. No model takes part in finding or ordering.",
  category: "The kind of risk the detector reports.",
};

/** Findings of one repository shown before "Show all". */
const BLOCK_OPEN = 5;

const STATUS_TEXT = { failed: "failed", missing: "not analysed yet" } as const;

interface DetectorRow {
  detector: string;
  total: number;
  capped: boolean;
  repos: { name: string; display: string; count: number; capped: boolean }[];
}

/** The score as a secondary figure: it only orders findings inside one repository, so it must not lead the row. */
function Score({ score }: { score: number }) {
  const band = scoreBand(score);
  return (
    <span className="inline-flex items-baseline gap-1.5 whitespace-nowrap" title="Score within its repository">
      <span className="text-[13px] text-foreground tabular-nums">{formatScore(score)}</span>
      {band ? <span className="text-xs text-muted-foreground">{band.label}</span> : null}
    </span>
  );
}

interface RowsProps {
  rows: readonly OrgFindingRow[];
  /** The in-turn list names the repository in every row; a block of one repository does not. */
  showRepo: boolean;
  linked: ReadonlySet<string>;
  hrefOf: (row: OrgFindingRow) => string;
  /** Draw the header row of the columns. */
  header?: boolean;
}

// Fixed column widths instead of a table: the rows of a block and of its "Show all" fold are two lists
// and still line up. The position column fits "#20" and a repository name cut to its width.
const COLS = { repo: "sm:grid-cols-[minmax(0,10rem)_minmax(0,1fr)_7rem]", rank: "sm:grid-cols-[3rem_minmax(0,1fr)_7rem]" };

/**
 * Findings as rows from sm on, and below sm as stacked cards whose first line holds the position, the
 * repository and the score, the way the repo findings list reads on a phone.
 */
function FindingRows({ rows, showRepo, linked, hrefOf, header = false }: RowsProps) {
  const cols = showRepo ? COLS.repo : COLS.rank;
  return (
    <div className="flex min-w-0 flex-col">
      {header ? (
        <div className={cn("grid gap-x-4 border-b border-border px-5 py-2.5 text-xs font-medium text-muted-foreground max-sm:hidden", cols)} aria-hidden="true">
          <span>Position</span>
          <span>Finding</span>
          <span className="text-right" title="Score within its repository">Score</span>
        </div>
      ) : null}
      <ol className={cn("m-0 flex list-none flex-col p-0", showRepo ? "max-sm:gap-3 sm:divide-y sm:divide-border" : "divide-y divide-border")}>
        {rows.map((row) => {
          const title = row.finding.title || row.finding.key || row.finding.id;
          return (
            <li
              key={`${row.repo}:${row.finding.id}`}
              className={cn("grid min-w-0 gap-x-4 gap-y-1.5 px-4 py-3 sm:px-5", cols, showRepo && "max-sm:rounded-lg max-sm:bg-card max-sm:shadow-card")}
            >
              <span className="flex min-w-0 items-baseline justify-between gap-3 text-xs text-muted-foreground sm:hidden">
                <span className="min-w-0 truncate" title={showRepo ? row.repoName : undefined}>
                  <b className="font-semibold text-chart-1 tabular-nums">#{row.finding.rank}</b>
                  {showRepo ? ` in ${row.repoName}` : null}
                </span>
                <Score score={row.finding.score} />
              </span>
              <span className="flex min-w-0 flex-col gap-0.5 max-sm:hidden">
                <span className="font-semibold text-chart-1 tabular-nums">#{row.finding.rank}</span>
                {showRepo ? (
                  <span className="truncate text-xs text-muted-foreground" title={row.repoName}>
                    in {row.repoName}
                  </span>
                ) : null}
              </span>
              <span className="flex min-w-0 flex-col gap-1">
                {linked.has(row.repo) ? (
                  <AppLink href={hrefOf(row)} className="text-sm font-semibold text-foreground [overflow-wrap:anywhere] hover:text-primary">
                    {title}
                  </AppLink>
                ) : (
                  <span className="text-sm font-semibold [overflow-wrap:anywhere]">{title}</span>
                )}
                <span className="flex flex-wrap items-center gap-1.5">
                  <Chip mono>{row.finding.detector}</Chip>
                  {row.finding.category ? <Chip>{row.finding.category.replace(/_/g, " ")}</Chip> : null}
                  {row.finding.modules.slice(0, 3).map((module) => (
                    <span key={module} className="font-mono text-xs text-muted-foreground [overflow-wrap:anywhere]">
                      {module}
                    </span>
                  ))}
                  {row.finding.modules.length > 3 ? <span className="text-xs text-faint">+{row.finding.modules.length - 3}</span> : null}
                </span>
              </span>
              <span className="text-right max-sm:hidden">
                <Score score={row.finding.score} />
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export default async function OrgFindingsPage(props: PageProps<"/org/[org]/findings">) {
  const [{ org }, search] = await Promise.all([props.params, props.searchParams]);
  const [rollup, ref, linked] = await Promise.all([getOrg(org), orgRef(org), linkedRepos()]);
  const name = rollup?.display_name ?? ref?.display_name ?? org;
  if (!rollup) return <NoRollup title="Findings" org={org} name={name} />;

  const turns = firstParam(search.view) === "turns";
  const view = turns ? "turns" : undefined;
  const all = interleaveFindings(rollup.repos);
  const displayOf = new Map(rollup.repos.map((repo) => [repo.name, repo.display_name]));
  const chosen: Record<OrgFindingFilter, string> = {
    repo: firstParam(search.repo) ?? "",
    detector: firstParam(search.detector) ?? "",
    category: firstParam(search.category) ?? "",
  };
  const current: OrgFindingsParams = { view, repo: chosen.repo || undefined, detector: chosen.detector || undefined, category: chosen.category || undefined };
  const filtered = ORG_FINDING_FILTERS.some((filter) => chosen[filter] !== "");
  const rows = filterFindings(all, chosen);
  const hrefWith = (filter: OrgFindingFilter, value: string) => orgFindingsHref(org, { ...current, [filter]: value || undefined });
  const clearHref = orgFindingsHref(org, { view });
  const hrefOf = (row: OrgFindingRow) => findingFromOrgHref(row.repo, row.finding.id, org, current);
  const labelOf: Record<OrgFindingFilter, (value: string) => string> = {
    repo: (value) => displayOf.get(value) ?? value,
    detector: (value) => value,
    category: (value) => value.replace(/_/g, " "),
  };

  // As on the repo page: an option counts the rows that pass the other filters, and the options come from all rows.
  const groups: FilterGroup[] =
    all.length > 0
      ? ORG_FINDING_FILTERS.map((filter) => {
          const others = filterFindings(all, chosen, filter);
          const here = new Map(countValues(others, filter));
          return {
            param: filter,
            label: LABELS[filter],
            tip: TIPS[filter],
            value: chosen[filter],
            options: [
              { value: "", label: "All", count: others.length, href: hrefWith(filter, "") },
              ...countValues(all, filter).map(([value]) => ({ value, label: labelOf[filter](value), count: here.get(value) ?? 0, href: hrefWith(filter, value) })),
            ],
          };
        })
      : [];

  const ranked = rollup.repos.reduce((sum, repo) => sum + repo.findings.ranked, 0);
  const shownPerRepo = Math.max(0, ...rollup.repos.map((repo) => repo.top_findings.length));
  const withoutData = rollup.repos.filter((repo) => repo.status !== "ok");
  const caps = detectorsAtCap(rollup.repos);

  const detectorRows: DetectorRow[] = [...new Set(rollup.repos.flatMap((repo) => Object.keys(repo.findings.by_detector)))]
    .map((detector) => {
      const repos = rollup.repos
        .filter((repo) => (repo.findings.by_detector[detector] ?? 0) > 0)
        .map((repo) => ({ name: repo.name, display: repo.display_name, count: repo.findings.by_detector[detector] ?? 0, capped: repo.findings.at_cap.includes(detector) }));
      return { detector, total: repos.reduce((sum, repo) => sum + repo.count, 0), capped: caps.has(detector), repos };
    })
    .filter((row) => row.total > 0)
    .sort((a, b) => b.total - a.total || (a.detector < b.detector ? -1 : 1));

  const detectorColumns: Column<DetectorRow>[] = [
    { id: "detector", header: "Detector", cell: (row) => <Chip mono>{row.detector}</Chip> },
    {
      id: "total",
      header: "Ranked findings",
      numeric: true,
      cell: (row) => (
        <span title={row.capped ? "A repository reached the limit of findings per snapshot for this detector, so it may have more" : undefined}>
          {row.capped ? "at least " : ""}
          {formatInt(row.total)}
        </span>
      ),
    },
    {
      id: "repos",
      header: "In repositories",
      cell: (row) => (
        <span className="flex flex-wrap gap-x-3 gap-y-0.5">
          {row.repos.map((repo) => (
            <span key={repo.name} className="whitespace-nowrap">
              {repo.display} <span className="text-muted-foreground tabular-nums">{repo.capped ? `at least ${formatInt(repo.count)}` : formatInt(repo.count)}</span>
            </span>
          ))}
        </span>
      ),
    },
  ];

  const viewSwitch = (
    <Segmented
      label="Show"
      showLabel={false}
      className="shrink-0 self-start"
      options={[
        { label: "By repository", href: orgFindingsHref(org, { ...current, view: undefined }), active: !turns },
        { label: "One from each in turn", href: orgFindingsHref(org, { ...current, view: "turns" }), active: turns },
      ]}
    />
  );

  const summary = (
    <p className="text-base text-foreground">
      {filtered ? (
        <>
          <b className="tabular-nums">{rows.length}</b> of {all.length} findings match these filters
        </>
      ) : all.length >= ranked ? (
        <>
          All <b className="tabular-nums">{all.length}</b> ranked findings of <b className="tabular-nums">{rollup.repos.length}</b> {rollup.repos.length === 1 ? "repository" : "repositories"}
        </>
      ) : (
        <>
          The first <b className="tabular-nums">{shownPerRepo}</b> of each repository: <b className="tabular-nums">{all.length}</b> of {formatInt(ranked)} ranked findings
        </>
      )}
      {turns && withoutData.length > 0 ? (
        <span className="text-muted-foreground">
          {" "}
          - no findings from {withoutData.map((repo) => repo.display_name).join(", ")}, which the summary could not read
        </span>
      ) : null}
    </p>
  );

  const order = (
    <p className="text-[13px] text-muted-foreground">
      Scores are not comparable between repositories.{" "}
      {turns ? "Each repository's #1 first, then each #2." : "Repositories that more others use come first, then those with more ranked findings."}
    </p>
  );

  const repoLink = (repo: OrgRepo, className: string) =>
    linked.has(repo.name) ? (
      <AppLink href={`/${repo.name}`} className={cn("text-primary hover:underline", className)} title={repo.display_name}>
        {repo.display_name}
      </AppLink>
    ) : (
      <span className={className} title={repo.display_name}>
        {repo.display_name}
      </span>
    );

  const blocks = orderRepoBlocks(rollup.repos)
    .filter((repo) => !chosen.repo || repo.name === chosen.repo)
    .map((repo) => ({ repo, rows: rows.filter((row) => row.repo === repo.name) }))
    // A filtered list leaves out the repositories it empties; a repo without data stays, with its reason.
    .filter((block) => block.repo.status !== "ok" || block.rows.length > 0 || !filtered);

  const byRepo = (
    <div className="flex min-w-0 flex-col gap-4">
      {blocks.map(({ repo, rows: own }) => {
        const capped = repo.findings.at_cap.length > 0;
        return (
          <section key={repo.name} aria-label={repo.display_name} className="min-w-0 overflow-hidden rounded-lg bg-card shadow-card">
            <header className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b border-border px-4 py-3 sm:px-5">
              <span className="flex min-w-0 flex-wrap items-baseline gap-x-2.5 gap-y-1">
                <h2 className="min-w-0 truncate text-base font-semibold">{repoLink(repo, "font-semibold")}</h2>
                {repo.status === "ok" ? (
                  <span className="text-[13px] text-muted-foreground tabular-nums">
                    {capped ? "at least " : ""}
                    {formatInt(repo.findings.ranked)} ranked
                  </span>
                ) : (
                  <Chip tone={repo.status === "failed" ? "danger" : "neutral"}>{STATUS_TEXT[repo.status]}</Chip>
                )}
              </span>
              {repo.status === "ok" && linked.has(repo.name) && repo.findings.ranked > 0 ? (
                <AppLink
                  href={findingsHref(repo.name, { detector: chosen.detector || undefined, category: chosen.category || undefined })}
                  className="text-[13px] text-primary no-underline hover:underline"
                >
                  All its findings
                </AppLink>
              ) : null}
            </header>
            {repo.status !== "ok" ? (
              <p className="px-4 py-3 text-[13px] text-muted-foreground [overflow-wrap:anywhere] sm:px-5">
                {repo.status === "missing" ? "The repository has not been analysed yet." : (repo.error ?? "The summary could not read this repository.")}
              </p>
            ) : own.length === 0 ? (
              <p className="px-4 py-3 text-[13px] text-muted-foreground sm:px-5">No ranked findings at its latest snapshot.</p>
            ) : (
              <>
                <FindingRows rows={own.slice(0, BLOCK_OPEN)} showRepo={false} linked={linked} hrefOf={hrefOf} />
                {own.length > BLOCK_OPEN ? (
                  <Fold summary={`Show all ${own.length}`} className="border-t border-border px-4 py-2.5 sm:px-5" contentClassName="-mx-4 mt-2 -mb-2.5 border-t border-border sm:-mx-5">
                    <FindingRows rows={own.slice(BLOCK_OPEN)} showRepo={false} linked={linked} hrefOf={hrefOf} />
                  </Fold>
                ) : null}
              </>
            )}
          </section>
        );
      })}
    </div>
  );

  const inTurn = (
    <div className="min-w-0 sm:overflow-hidden sm:rounded-lg sm:bg-card sm:shadow-card">
      <FindingRows rows={rows} showRepo linked={linked} hrefOf={hrefOf} header />
    </div>
  );

  const results = (
    // The target of "Skip to results" in the filter column.
    <div id="results" tabIndex={-1} className="flex min-w-0 scroll-mt-4 flex-col gap-4 outline-none">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between sm:gap-6">
        {summary}
        {all.length > 0 ? viewSwitch : null}
      </div>
      {all.length > 0 ? order : null}
      {all.length === 0 ? (
        <EmptyState title="No ranked findings in this organisation" mood="calm">
          <p>None of the repositories has a ranked finding at its latest snapshot.</p>
        </EmptyState>
      ) : rows.length === 0 ? (
        <EmptyState
          title="No finding matches these filters"
          mood="calm"
          action={
            <Button asChild variant="outline" size="sm">
              <AppLink href={clearHref} scroll={false}>
                Clear filters
              </AppLink>
            </Button>
          }
        />
      ) : turns ? (
        inTurn
      ) : (
        byRepo
      )}
      {detectorRows.length > 0 ? (
        <Panel title="Per detector" description="All ranked findings at the latest snapshot, not only the ones listed above" flush>
          <div className="overflow-x-auto">
            <DataTable columns={detectorColumns} rows={detectorRows} rowKey={(row) => row.detector} />
          </div>
        </Panel>
      ) : null}
    </div>
  );

  return (
    <div className="flex flex-col gap-5">
      <PageHeader title="Findings" description={`The top findings of every repository of ${name}, each with its position in its own repository.`} />
      {groups.length > 0 ? (
        <div className="grid items-start gap-4 lg:grid-cols-[266px_minmax(0,1fr)] lg:gap-8">
          <FilterSidebar title="Filter findings" groups={groups} clearHref={filtered ? clearHref : undefined} skipTo="results" className="max-lg:hidden" />
          {/* On a narrow screen the same filters become one row of pills that scrolls sideways. */}
          <div role="search" aria-label="Filters" className="flex min-w-0 items-center gap-2 overflow-x-auto pb-1 lg:hidden">
            {groups.map((entry) => (
              <ParamSelect
                key={entry.param}
                param={entry.param}
                label={entry.label}
                value={entry.value}
                allLabel={`all (${entry.options[0]?.count ?? 0})`}
                options={entry.options.slice(1).map((option) => ({ value: option.value, label: `${option.label} (${option.count})` }))}
                className="h-9 shrink-0"
              />
            ))}
            {filtered ? (
              <Button asChild variant="link" size="sm" className="shrink-0">
                <AppLink href={clearHref} scroll={false}>
                  <X data-icon="inline-start" aria-hidden="true" />
                  Clear
                </AppLink>
              </Button>
            ) : null}
          </div>
          {results}
        </div>
      ) : (
        results
      )}
    </div>
  );
}
