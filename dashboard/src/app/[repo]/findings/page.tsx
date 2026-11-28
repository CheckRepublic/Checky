import { Info, TriangleAlert, X } from "lucide-react";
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
import { FindingList } from "@/components/views/FindingList";
import { ParamSelect } from "@/components/views/ParamSelect";
import { SnapshotSwitch } from "@/components/views/SnapshotSwitch";
import { getManifest } from "@/lib/board";
import { compareFindings, findingsAnalysed, getFindings, type Finding } from "@/lib/findings";
import { findingHref, findingsHref } from "@/lib/links";
import { parsePersona } from "@/lib/persona";
import { SNAPSHOT_PARAM, firstParam } from "@/lib/snapshots";

export const metadata: Metadata = { title: "Findings" };

/** Rows of one page. A large repo has several hundred findings, and a page sends only the rows it shows. */
const PAGE = 50;
/** Findings that are gone, shown as full rows. The rest is one line each. */
const GONE_OPEN = 10;

function countBy(findings: readonly Finding[], key: (finding: Finding) => string[]): { value: string; count: number }[] {
  const counts = new Map<string, number>();
  for (const finding of findings) {
    for (const value of key(finding)) {
      if (value) counts.set(value, (counts.get(value) ?? 0) + 1);
    }
  }
  return [...counts.entries()].map(([value, count]) => ({ value, count })).sort((a, b) => b.count - a.count || a.value.localeCompare(b.value));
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

/** The flush card that holds one list of a tab, with an optional quiet line on top. */
function ListCard({ caption, children }: { caption?: ReactNode; children: ReactNode }) {
  return (
    <Card className="gap-0 py-0">
      {caption ? <div className="flex items-center gap-1 border-b border-border px-5 py-3 text-[13px] text-muted-foreground">{caption}</div> : null}
      {children}
    </Card>
  );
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
  const detector = firstParam(search.detector) ?? "";
  const category = firstParam(search.category) ?? "";
  const moduleFilter = firstParam(search.module) ?? "";
  const pageParam = Number(firstParam(search.page));

  const total = findings.ranked.length + findings.notAnalysed.length + findings.unranked.length;
  const snapshotParam = firstParam(search[SNAPSHOT_PARAM]) ? snapshot?.label : undefined;
  const base = { snapshot: snapshotParam };
  const hrefFor = (label: string) => findingsHref(repo, { snapshot: label, detector: detector || undefined, category: category || undefined });

  const matches = (finding: Finding) =>
    (detector === "" || finding.detector === detector) && (category === "" || finding.category === category) && (moduleFilter === "" || finding.modules.includes(moduleFilter));
  const ranked = findings.ranked.filter(matches);
  const unranked = findings.unranked.filter(matches);
  const notAnalysed = findings.notAnalysed.filter(matches);
  const pages = Math.max(1, Math.ceil(ranked.length / PAGE));
  const page = Number.isInteger(pageParam) && pageParam >= 1 ? Math.min(pageParam, pages) : 1;
  const shown = ranked.slice((page - 1) * PAGE, page * PAGE);
  const pageHref = (number: number) =>
    findingsHref(repo, {
      ...base,
      detector: detector || undefined,
      category: category || undefined,
      module: moduleFilter || undefined,
      page: number > 1 ? String(number) : undefined,
    });
  const filtered = detector !== "" || category !== "" || moduleFilter !== "";
  // The same filters apply to what changed against the earlier snapshot of the comparison.
  const fresh = comparison ? comparison.fresh.filter(matches) : [];
  const gone = comparison ? comparison.gone.filter(matches) : [];

  const analysed = [...findings.ranked, ...findings.unranked];
  const filterFindings = total > 0 ? analysed : comparison?.gone ?? [];
  const detectors = countBy(filterFindings, (finding) => [finding.detector]);
  const categories = countBy(filterFindings, (finding) => [finding.category]);
  const modules = countBy([...filterFindings, ...findings.notAnalysed], (finding) => finding.modules).sort((a, b) => a.value.localeCompare(b.value));
  const clearHref = findingsHref(repo, base);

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
              <ListCard>
                <FindingList repo={repo} notes={shown.map((finding) => finding.id)} persona={persona} />
                {pages > 1 ? (
                  <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-5 py-3">
                    <span className="text-[13px] text-muted-foreground tabular-nums">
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
                ) : null}
              </ListCard>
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
            <ListCard
              caption={
                <>
                  Findings of {comparison.earlier.label} that {snapshot?.label ?? "this snapshot"} no longer has, with their rank at {comparison.earlier.label}
                  <InfoTip label="When a finding counts as gone">
                    A finding counts as gone only when its detector checked this snapshot in full. A detector at its limit of findings per snapshot may still have it, so its
                    findings are not listed here.
                  </InfoTip>
                </>
              }
            >
              <FindingList repo={repo} notes={gone.slice(0, GONE_OPEN).map((finding) => finding.id)} persona={persona} />
              {gone.length > GONE_OPEN ? (
                <Collapsible className="border-t border-border">
                  <CollapsibleTrigger asChild>
                    <Button variant="link" size="sm" className="mx-2 my-1">
                      Show {gone.length - GONE_OPEN} more
                    </Button>
                  </CollapsibleTrigger>
                  <CollapsibleContent>
                    <ol className="m-0 flex list-none flex-col gap-1 px-5 pt-1 pb-4 text-[13px]">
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
              ) : null}
            </ListCard>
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
            <ListCard caption="Candidates that the ranking did not place">
              <FindingList repo={repo} notes={unranked.map((finding) => finding.id)} persona={persona} />
            </ListCard>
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
            <div className="flex flex-col gap-3">
              <Alert variant="warning" role="note">
                <TriangleAlert aria-hidden="true" />
                <AlertDescription className="text-foreground">
                  A source was missing for these entries. They are not findings about the code, and they do not mean that there is no problem.
                </AlertDescription>
              </Alert>
              <ListCard>
                <FindingList repo={repo} notes={notAnalysed.map((finding) => finding.id)} persona={persona} />
              </ListCard>
            </div>
          ),
        }
      : null;

  const tabs = [rankedTab, goneTab, unrankedTab, notAnalysedTab].filter((tab): tab is HashTab => tab !== null);

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="Findings"
        meta={
          <>
            <span>{findings.ranked.length} ranked</span>
            {findings.notAnalysed.length > 0 ? <span>{findings.notAnalysed.length} not analysed</span> : null}
            {total > 0 ? <span>{detectors.length} detectors</span> : null}
          </>
        }
      >
        <SnapshotSwitch snapshots={manifest?.snapshots ?? []} current={snapshot?.label} hrefFor={hrefFor} />
      </PageHeader>

      {total > 0 || comparison?.gone.length ? (
        <Card size="sm" role="search" aria-label="Filters" className="flex-row flex-wrap items-center gap-2 px-4 py-3">
          <ParamSelect
            param="detector"
            label="Detector"
            value={detector}
            allLabel={`all (${filterFindings.length})`}
            options={detectors.map((entry) => ({ value: entry.value, label: `${entry.value} (${entry.count})` }))}
            reset={["page"]}
          />
          <ParamSelect
            param="category"
            label="Category"
            value={category}
            allLabel="all"
            options={categories.map((entry) => ({ value: entry.value, label: `${entry.value.replace(/_/g, " ")} (${entry.count})` }))}
            reset={["page"]}
          />
          <ParamSelect
            param="module"
            label="Module"
            value={moduleFilter}
            allLabel="all"
            options={modules.map((entry) => ({ value: entry.value, label: `${entry.value} (${entry.count})` }))}
            reset={["page"]}
          />
          {filtered ? (
            <Button asChild variant="link" size="sm">
              <AppLink href={clearHref} scroll={false}>
                <X data-icon="inline-start" aria-hidden="true" />
                Clear filters
              </AppLink>
            </Button>
          ) : null}
          {total > 0 ? (
            <span className="ml-auto text-[13px] text-muted-foreground tabular-nums">
              {filtered ? `${ranked.length} of ${findings.ranked.length} ranked` : `${findings.ranked.length} ranked`}
            </span>
          ) : null}
        </Card>
      ) : null}

      {comparison ? (
        <Alert variant="info" role="note" className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
          <Info aria-hidden="true" className="size-4 text-primary" />
          <span className="flex items-center gap-1">
            <span>
              Against {comparison.earlier.label}: <span className="font-semibold tabular-nums">{fresh.length}</span> new,{" "}
              {gone.length > 0 ? (
                <a href="#gone" className="text-primary hover:underline">
                  <span className="font-semibold tabular-nums">{gone.length}</span> gone
                </a>
              ) : (
                <>
                  <span className="font-semibold tabular-nums">0</span> gone
                </>
              )}
              {filtered ? <span className="text-muted-foreground"> with these filters</span> : null}
            </span>
            <InfoTip label="How findings are compared">A finding counts as the same when its detector and its subjects are the same.</InfoTip>
          </span>
          <AppLink href={hrefFor(comparison.earlier.label)} scroll={false} className="text-primary hover:underline sm:ml-auto">
            Show {comparison.earlier.label}
          </AppLink>
        </Alert>
      ) : null}

      {total === 0 ? (
        findingsAnalysed(manifest, snapshot) ? (
          <EmptyState title="No findings for this snapshot" mood="calm">
            <p>Completed detector runs reported no findings.</p>
          </EmptyState>
        ) : (
          <EmptyState title="Findings analysis unavailable" command="checky run">
            <p>The export has no completed detector run for this snapshot.</p>
          </EmptyState>
        )
      ) : null}

      {tabs.length > 0 ? <HashTabs label="Finding lists" defaultValue={tabs[0]?.value} tabs={tabs} /> : null}
    </div>
  );
}
