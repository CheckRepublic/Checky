import { ArrowDownWideNarrow, Square, SquareCheck, TriangleAlert, X } from "lucide-react";
import type { Metadata } from "next";
import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { EmptyState } from "@/components/EmptyState";
import { HashTabs, type HashTab } from "@/components/HashTabs";
import { InfoTip } from "@/components/InfoTip";
import { PageHeader } from "@/components/PageHeader";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Pagination, PaginationContent, PaginationEllipsis, PaginationItem } from "@/components/ui/pagination";
import { FilterSidebar, type FilterGroup } from "@/components/views/FilterSidebar";
import { FindingList, type FindingLabel } from "@/components/views/FindingList";
import { ParamSelect } from "@/components/views/ParamSelect";
import { SnapshotSwitch } from "@/components/views/SnapshotSwitch";
import { TopicList } from "@/components/views/TopicList";
import { getManifest, getNotes } from "@/lib/board";
import { compareFindings, findingsAnalysed, getFindings, type Finding } from "@/lib/findings";
import { findingHref, findingsHref } from "@/lib/links";
import { parsePersona, personaInfo, type Persona } from "@/lib/persona";
import { SNAPSHOT_PARAM, firstParam } from "@/lib/snapshots";
import { getDismissals, triageKey } from "@/lib/triage";
import type { Snapshot } from "@/lib/types";

export const metadata: Metadata = { title: "Findings" };

/** Rows of one page. A large repo has several hundred findings, and a page sends only the rows it shows. */
const PAGE = 50;
/** Findings that are gone, shown as full rows. The rest is one line each. */
const GONE_OPEN = 10;
/** Modules listed in the filter column before "Show more". */
const MODULES_OPEN = 8;
/** The briefing view shows at most this many fix-first findings, so the label marks no more. */
const MAX_FIX_FIRST = 10;

type FilterParam = "detector" | "category" | "module";
const VALUES: Record<FilterParam, (finding: Finding) => string[]> = {
  detector: (finding) => [finding.detector],
  category: (finding) => [finding.category],
  module: (finding) => finding.modules,
};

function countBy(findings: readonly Finding[], key: (finding: Finding) => string[]): Map<string, number> {
  const counts = new Map<string, number>();
  for (const finding of findings) {
    for (const value of key(finding)) {
      if (value) counts.set(value, (counts.get(value) ?? 0) + 1);
    }
  }
  return counts;
}

/** Page numbers to show: the first, the last and two around the current one, with null for a gap. */
function pageWindow(page: number, pages: number): (number | null)[] {
  const wanted = [...new Set([1, page - 1, page, page + 1, pages])].filter((n) => n >= 1 && n <= pages).sort((a, b) => a - b);
  const out: (number | null)[] = [];
  for (const n of wanted) {
    const last = out.at(-1);
    if (typeof last === "number" && n - last > 1) out.push(n - last === 2 ? last + 1 : null);
    out.push(n);
  }
  return out;
}

/**
 * The findings the briefing of this persona names first at this snapshot, read from the same note and field as
 * the briefing view. The briefing picks them in rank order (ADR 0138), so the label adds no order of its own.
 */
async function fixFirstLabel(repo: string, persona: Persona, snapshot: Snapshot | null): Promise<FindingLabel | undefined> {
  if (!snapshot) return undefined;
  const note = (await getNotes(repo, "briefing")).find(
    (entry) => entry.payload.persona === persona && entry.frame === snapshot.frame && entry.status !== "rejected" && entry.status !== "superseded",
  );
  const raw = Array.isArray(note?.payload.fix_first) ? note.payload.fix_first : [];
  const ids = new Set<string>();
  for (const entry of raw.slice(0, MAX_FIX_FIRST)) {
    if (typeof entry !== "object" || entry === null) continue;
    for (const field of ["ranked", "finding"] as const) {
      const id = (entry as Record<string, unknown>)[field];
      if (typeof id === "string" && id) ids.add(id);
    }
  }
  if (ids.size === 0) return undefined;
  // The newcomer briefing lists the same findings as places to be careful with, not as work to do.
  const label = persona === "newcomer" ? "Take care here" : "Fix first";
  return {
    ids,
    label,
    tip: (
      <>
        The {personaInfo(persona).label} briefing for {snapshot.label} names this finding under &quot;{label}&quot;. It takes the findings in rank order and lists only a few of one
        detector, so it can skip a rank.
      </>
    ),
  };
}

function Caption({ children }: { children: ReactNode }) {
  return <p className="flex items-center gap-1 text-sm text-muted-foreground">{children}</p>;
}

export default async function FindingsPage(props: PageProps<"/[repo]/findings">) {
  const [{ repo }, search] = await Promise.all([props.params, props.searchParams]);
  const [manifest, findings, comparison] = await Promise.all([
    getManifest(repo),
    getFindings(repo, firstParam(search[SNAPSHOT_PARAM])),
    compareFindings(repo, firstParam(search[SNAPSHOT_PARAM])),
  ]);
  const snapshot = findings.snapshot;
  const persona = parsePersona(search.persona);
  const label = await fixFirstLabel(repo, persona, snapshot);
  const chosen: Record<FilterParam, string> = {
    detector: firstParam(search.detector) ?? "",
    category: firstParam(search.category) ?? "",
    module: firstParam(search.module) ?? "",
  };
  const pageParam = Number(firstParam(search.page));
  const showDismissed = firstParam(search.dismissed) === "1";
  const dismissals = getDismissals(repo);
  const isDismissed = (finding: Finding) => triageKey(finding) in dismissals;

  const total = findings.ranked.length + findings.notAnalysed.length + findings.unranked.length;
  const snapshotParam = firstParam(search[SNAPSHOT_PARAM]) ? snapshot?.label : undefined;
  const base = { snapshot: snapshotParam, dismissed: showDismissed ? "1" : undefined };
  const hrefFor = (snapshotLabel: string) => findingsHref(repo, { snapshot: snapshotLabel, dismissed: base.dismissed, detector: chosen.detector || undefined, category: chosen.category || undefined, module: chosen.module || undefined });
  /** The page with one filter changed. A new filter starts again at page 1. */
  const filterHref = (param: FilterParam, value: string) =>
    findingsHref(repo, {
      ...base,
      detector: (param === "detector" ? value : chosen.detector) || undefined,
      category: (param === "category" ? value : chosen.category) || undefined,
      module: (param === "module" ? value : chosen.module) || undefined,
    });

  // Dismissed findings leave every list and every count unless the toggle brings them back.
  const matchesExcept = (finding: Finding, skip?: FilterParam) =>
    (showDismissed || !isDismissed(finding)) &&
    (Object.keys(VALUES) as FilterParam[]).every((param) => param === skip || chosen[param] === "" || VALUES[param](finding).includes(chosen[param]));
  const matches = (finding: Finding) => matchesExcept(finding);
  const ranked = findings.ranked.filter(matches);
  const unranked = findings.unranked.filter(matches);
  const notAnalysed = findings.notAnalysed.filter(matches);
  const pages = Math.max(1, Math.ceil(ranked.length / PAGE));
  const page = Number.isInteger(pageParam) && pageParam >= 1 ? Math.min(pageParam, pages) : 1;
  const shown = ranked.slice((page - 1) * PAGE, page * PAGE);
  const pageHref = (number: number) =>
    findingsHref(repo, {
      ...base,
      detector: chosen.detector || undefined,
      category: chosen.category || undefined,
      module: chosen.module || undefined,
      page: number > 1 ? String(number) : undefined,
    });
  const filtered = chosen.detector !== "" || chosen.category !== "" || chosen.module !== "";
  // The same filters apply to what changed against the earlier snapshot of the comparison.
  const fresh = comparison ? comparison.fresh.filter(matches) : [];
  const gone = comparison ? comparison.gone.filter(matches) : [];

  // Every list of the page is filtered, so the counts cover all of them. A snapshot without findings
  // still has the gone ones of the comparison to filter.
  const pool = total > 0 ? [...findings.ranked, ...findings.unranked, ...findings.notAnalysed] : (comparison?.gone ?? []);
  const listed = findings.ranked.filter((finding) => showDismissed || !isDismissed(finding));
  const dismissedCount = pool.filter(isDismissed).length;
  const detectorCount = new Set(listed.map((finding) => finding.detector).filter(Boolean)).size;
  const clearHref = findingsHref(repo, base);

  // An option lists its count among the findings that pass the other two filters, so a number says
  // what the click will show. The options themselves come from the whole snapshot and do not jump around.
  const group = (param: FilterParam, name: string, tip: ReactNode, format: (value: string) => string = (value) => value): FilterGroup => {
    const everywhere = countBy(pool, VALUES[param]);
    const here = countBy(
      pool.filter((finding) => matchesExcept(finding, param)),
      VALUES[param],
    );
    const values = [...everywhere.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([value]) => value);
    return {
      param,
      label: name,
      tip,
      value: chosen[param],
      cap: param === "module" ? MODULES_OPEN + 1 : undefined,
      options: [
        { value: "", label: "All", count: pool.filter((finding) => matchesExcept(finding, param)).length, href: filterHref(param, "") },
        ...values.map((value) => ({ value, label: format(value), count: here.get(value) ?? 0, href: filterHref(param, value) })),
      ],
    };
  };
  const groups =
    pool.length > 0
      ? [
          group("detector", "Detector", "The deterministic check that found it. No model takes part in finding or ordering."),
          group("category", "Category", "The kind of risk the detector reports.", (value) => value.replace(/_/g, " ")),
          group("module", "Module", "A finding counts for every module it names."),
        ]
      : [];

  const sortNote = (
    <span className="inline-flex h-9 shrink-0 items-center gap-1.5 self-start rounded-full border border-border bg-card pr-1.5 pl-3 text-xs whitespace-nowrap text-foreground">
      <ArrowDownWideNarrow className="size-4 text-muted-foreground" aria-hidden="true" />
      Sorted by score
      <InfoTip label="How the order is made">
        score = severity × reach × activity × confidence, each factor between 0 and 1, from config/ranking.yaml. Ties go to the higher severity. No model takes part in the
        order, and it cannot be changed here.
      </InfoTip>
    </span>
  );

  const dismissedToggle =
    dismissedCount > 0 || showDismissed ? (
      <AppLink
        href={findingsHref(repo, { ...base, dismissed: showDismissed ? undefined : "1", detector: chosen.detector || undefined, category: chosen.category || undefined, module: chosen.module || undefined })}
        scroll={false}
        role="checkbox"
        aria-checked={showDismissed}
        className="inline-flex h-9 shrink-0 items-center gap-1.5 self-start rounded-full border border-border bg-card px-3 text-xs whitespace-nowrap text-foreground no-underline hover:border-primary"
      >
        {showDismissed ? <SquareCheck className="size-4 text-primary" aria-hidden="true" /> : <Square className="size-4 text-muted-foreground" aria-hidden="true" />}
        Show dismissed ({dismissedCount})
      </AppLink>
    ) : null;

  const summary =
    total > 0 ? (
      <p className="text-base text-foreground">
        {filtered ? (
          <>
            <b className="tabular-nums">{ranked.length}</b> of {listed.length} ranked findings match these filters
          </>
        ) : (
          <>
            <b className="tabular-nums">{listed.length}</b> ranked findings from <b className="tabular-nums">{detectorCount}</b> {detectorCount === 1 ? "detector" : "detectors"}
            {findings.notAnalysed.length > 0 ? (
              <>
                , <b className="tabular-nums">{findings.notAnalysed.length}</b> not analysed
              </>
            ) : null}
          </>
        )}
        {comparison ? (
          <>
            {" "}
            - <b className="tabular-nums">{fresh.length}</b> new and{" "}
            {gone.length > 0 ? (
              <a href="#gone" className="text-primary hover:underline">
                <b className="tabular-nums">{gone.length}</b> gone
              </a>
            ) : (
              <>
                <b className="tabular-nums">0</b> gone
              </>
            )}{" "}
            since {comparison.earlier.label}
            <InfoTip label="How findings are compared" className="ml-0.5">
              A finding counts as the same when its detector and its subjects are the same.
            </InfoTip>{" "}
            <AppLink href={hrefFor(comparison.earlier.label)} scroll={false} className="text-primary no-underline hover:underline">
              Show {comparison.earlier.label}
            </AppLink>
          </>
        ) : null}
      </p>
    ) : comparison && gone.length > 0 ? (
      <p className="text-base text-foreground">
        <b className="tabular-nums">{gone.length}</b> findings of {comparison.earlier.label} are gone
      </p>
    ) : null;

  const pagination =
    pages > 1 ? (
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="text-sm text-muted-foreground tabular-nums">
          Ranks {(page - 1) * PAGE + 1} to {(page - 1) * PAGE + shown.length} of {ranked.length}
        </span>
        <Pagination aria-label="Pages of the ranked findings" className="mx-0 w-auto">
          <PaginationContent>
            {page > 1 ? (
              <PaginationItem>
                <Button asChild variant="ghost" size="sm">
                  <AppLink href={pageHref(page - 1)} scroll={false} aria-label="Previous page">
                    Previous
                  </AppLink>
                </Button>
              </PaginationItem>
            ) : null}
            {pageWindow(page, pages).map((number, index) =>
              number === null ? (
                <PaginationItem key={`gap-${index}`}>
                  <PaginationEllipsis />
                </PaginationItem>
              ) : (
                <PaginationItem key={number}>
                  <Button asChild variant={number === page ? "outline" : "ghost"} size="icon-sm">
                    <AppLink href={pageHref(number)} scroll={false} aria-current={number === page ? "page" : undefined} className="tabular-nums">
                      {number}
                    </AppLink>
                  </Button>
                </PaginationItem>
              ),
            )}
            {page < pages ? (
              <PaginationItem>
                <Button asChild variant="ghost" size="sm">
                  <AppLink href={pageHref(page + 1)} scroll={false} aria-label="Next page">
                    Next
                  </AppLink>
                </Button>
              </PaginationItem>
            ) : null}
          </PaginationContent>
        </Pagination>
      </div>
    ) : null;

  const rankedTab: HashTab | null =
    total > 0
      ? {
          value: "ranked",
          label: "Ranked",
          count: ranked.length,
          content:
            ranked.length === 0 ? (
              <EmptyState
                title="No ranked finding matches these filters"
                mood="calm"
                action={
                  <Button asChild variant="outline" size="sm">
                    <AppLink href={clearHref} scroll={false}>
                      Clear filters
                    </AppLink>
                  </Button>
                }
              >
                <p>{findings.ranked.length} ranked findings exist for this snapshot.</p>
              </EmptyState>
            ) : (
              <div className="flex flex-col gap-4">
                <FindingList repo={repo} notes={shown.map((finding) => finding.id)} persona={persona} layout="cards" label={label} />
                {pagination}
              </div>
            ),
        }
      : null;

  const goneTab: HashTab | null =
    comparison && gone.length > 0
      ? {
          value: "gone",
          label: "Gone",
          count: gone.length,
          content: (
            <div className="flex flex-col gap-4">
              <Caption>
                Findings of {comparison.earlier.label} that {snapshot?.label ?? "this snapshot"} no longer has, with their rank at {comparison.earlier.label}
                <InfoTip label="When a finding counts as gone">
                  A finding counts as gone only when its detector checked this snapshot in full. A detector at its limit of findings per snapshot may still have it, so its findings
                  are not listed here.
                </InfoTip>
              </Caption>
              <FindingList repo={repo} notes={gone.slice(0, GONE_OPEN).map((finding) => finding.id)} persona={persona} layout="cards" />
              {gone.length > GONE_OPEN ? (
                <Card className="gap-0 py-0">
                  <Collapsible>
                    <CollapsibleTrigger asChild>
                      <Button variant="link" size="sm" className="mx-4 my-2">
                        Show {gone.length - GONE_OPEN} more
                      </Button>
                    </CollapsibleTrigger>
                    <CollapsibleContent>
                      <ol className="m-0 flex list-none flex-col gap-1 px-4 pt-1 pb-4 text-sm">
                        {gone.slice(GONE_OPEN).map((finding) => (
                          <li key={finding.id} className="grid grid-cols-[2.25rem_minmax(0,1fr)_max-content] items-baseline gap-4">
                            <span className="text-right font-mono text-muted-foreground tabular-nums">{finding.rank ?? "n/a"}</span>
                            <AppLink href={findingHref(repo, finding.id)} className="text-foreground [overflow-wrap:anywhere] hover:text-primary">
                              {finding.title}
                            </AppLink>
                            <span className="text-xs text-faint">{finding.detector}</span>
                          </li>
                        ))}
                      </ol>
                    </CollapsibleContent>
                  </Collapsible>
                </Card>
              ) : null}
            </div>
          ),
        }
      : null;

  const unrankedTab: HashTab | null =
    unranked.length > 0
      ? {
          value: "unranked",
          label: "Without rank",
          count: unranked.length,
          content: (
            <div className="flex flex-col gap-4">
              <Caption>Candidates that the ranking did not place</Caption>
              <FindingList repo={repo} notes={unranked.map((finding) => finding.id)} persona={persona} layout="cards" />
            </div>
          ),
        }
      : null;

  const notAnalysedTab: HashTab | null =
    notAnalysed.length > 0
      ? {
          value: "not-analysed",
          label: "Not analysed",
          count: notAnalysed.length,
          content: (
            <div className="flex flex-col gap-4">
              <Alert variant="warning" role="note">
                <TriangleAlert aria-hidden="true" />
                <AlertDescription className="text-foreground">
                  A source was missing for these entries. They are not findings about the code, and they do not mean that there is no problem.
                </AlertDescription>
              </Alert>
              <FindingList repo={repo} notes={notAnalysed.map((finding) => finding.id)} persona={persona} layout="cards" />
            </div>
          ),
        }
      : null;

  const topicCount = manifest?.kinds.topic ?? 0;
  const topicsTab: HashTab | null = topicCount > 0 ? { value: "topics", label: "By topic", count: topicCount, content: <TopicList repo={repo} /> } : null;

  const tabs = [rankedTab, topicsTab, goneTab, unrankedTab, notAnalysedTab].filter((tab): tab is HashTab => tab !== null);

  const emptyState =
    total === 0 ? (
      findingsAnalysed(manifest, snapshot) ? (
        <EmptyState title="No findings for this snapshot" mood="calm">
          <p>Completed detector runs reported no findings.</p>
        </EmptyState>
      ) : (
        <EmptyState title="Findings analysis unavailable" command="checky run">
          <p>The export has no completed detector run for this snapshot.</p>
        </EmptyState>
      )
    ) : null;

  const results = (
    <div className="flex min-w-0 flex-col gap-4">
      {summary ? (
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between sm:gap-6">
          {summary}
          {total > 0 ? (
            <div className="flex flex-wrap gap-2 sm:justify-end">
              {dismissedToggle}
              {sortNote}
            </div>
          ) : null}
        </div>
      ) : null}
      {emptyState}
      {tabs.length > 0 ? <HashTabs label="Finding lists" defaultValue={tabs[0]?.value} tabs={tabs} /> : null}
    </div>
  );

  return (
    <div className="flex flex-col gap-5">
      <PageHeader title="Findings">
        <SnapshotSwitch snapshots={manifest?.snapshots ?? []} current={snapshot?.label} hrefFor={hrefFor} />
      </PageHeader>

      {groups.length > 0 ? (
        <div className="grid items-start gap-4 lg:grid-cols-[266px_minmax(0,1fr)] lg:gap-8">
          <FilterSidebar title="Filter findings" groups={groups} clearHref={filtered ? clearHref : undefined} className="max-lg:hidden" />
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
                reset={["page"]}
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
