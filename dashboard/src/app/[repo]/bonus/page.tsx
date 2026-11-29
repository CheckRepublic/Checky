import type { Metadata } from "next";
import { ChevronDown, TriangleAlert } from "lucide-react";

import { VerdictLedger } from "@/components/briefing/VerdictLedger";
import { EmptyState } from "@/components/EmptyState";
import { Fold } from "@/components/Fold";
import { NoteLink } from "@/components/NoteLink";
import { OpenOnHash } from "@/components/OpenOnHash";
import { PageGrid } from "@/components/PageGrid";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { Alert } from "@/components/ui/alert";
import { detectorCap, getManifest, getNotes } from "@/lib/board";
import { comparable as comparableOf, comparator, headline, monthOf, periodShifts, pickReport, sizeShifts } from "@/lib/cohort";
import { changepoints, listPairs, repoTrend } from "@/lib/drift";
import { getFindingIndex } from "@/lib/findings";
import { formatDate, formatInt, headSnapshot } from "@/lib/format";
import { readReview } from "@/lib/reviewDepth";
import { num, rec, str, strList, type Dict } from "@/lib/payload";
import { pickBalance } from "@/lib/verdict";

import { CHANGES, CohortBars, Cohorts, CohortTable, MarkerFacts, PULL_REQUESTS, type CohortGroup } from "./Cohorts";
import { Headline } from "./Headline";
import { plural } from "./numbers";
import { Growth, PeriodShifts, drawsOverTime } from "./PeriodShifts";
import { capsText, periodRows, PeriodsTable } from "./PeriodsTable";
import { coverageLine, coverageText, reworkHeadline, ReviewTrend, ruleText } from "./Review";
import { Structure } from "./Structure";

export const metadata: Metadata = { title: "Before and after the cutoff" };

/** The size of the code over time: what grew across the cutoff, in absolute terms. */
const GROWTH_METRICS = [
  { metric: "repo.loc", title: "Lines of code" },
  { metric: "repo.files", title: "Files" },
  { metric: "repo.cross_module_refs", title: "References between modules" },
] as const;

/** What the indexed chart may set on one plot: the size of the code and its module structure. lib/indexed.ts drops a small count. */
const INDEX_METRICS = [...GROWTH_METRICS, { metric: "repo.module_edges", title: "Module edges" }, { metric: "repo.cycle_count", title: "Module cycles" }] as const;
const GROWTH_IDS = new Set<string>(GROWTH_METRICS.map((entry) => entry.metric));

export default async function BonusPage(props: PageProps<"/[repo]/bonus">) {
  const { repo } = await props.params;
  const [manifest, reports, pairs] = await Promise.all([getManifest(repo), getNotes(repo, "cohort.report"), listPairs(repo)]);
  const name = manifest?.display_name ?? repo;
  const report = pickReport(reports, pairs);

  if (!report) {
    return (
      <PageGrid>
        <PageHeader title="Before and after the cutoff" description={name} />
        <EmptyState title="No comparison of the two periods yet" command="checky run">
          <p>This page compares the time before and after the cutoff date of the repository. The export holds no cohort.report note.</p>
        </EmptyState>
      </PageGrid>
    );
  }

  const pair = new Map(pairs.map((entry) => [entry.frame, entry])).get(report.frame) ?? null;
  const payload = report.payload;
  const cutoff = str(payload.cutoff);
  const month = monthOf(cutoff);
  const windowFrom = str(payload.window_from);
  const windowTo = str(payload.window_to);
  const before = rec(rec(payload.periods).before);
  const after = rec(rec(payload.periods).after);
  const cohorts = rec(payload.cohorts);
  const marked = rec(cohorts.marked);
  const unmarked = rec(cohorts.unmarked);
  const samePeriod = rec(cohorts.unmarked_same_period);
  const hasSamePeriod = num(samePeriod.n) !== null;
  const caveats = strList(payload.caveats);
  const labels = { before: pair?.fromLabel ?? "the earlier snapshot", after: pair?.toLabel ?? "the later snapshot" };
  // the snapshot of each period, as the cohort report names it: its frame key is "snap:" and 12 signs of the commit
  const frames = { before: `snap:${str(payload.commit_from).slice(0, 12)}`, after: `snap:${str(payload.commit).slice(0, 12)}` };
  const rows = periodRows(before, after, labels, (period, detector) => detectorCap(manifest, frames[period], detector));
  const anyCapped = rows.some((row) => row.capped);

  const comparable = comparableOf(before, after);
  const shifts = periodShifts(before, after);
  const said = headline({ month, shifts, comparable, marked });

  const [indexSeries, points, balances] = await Promise.all([repoTrend(repo, INDEX_METRICS), changepoints(repo), getNotes(repo, "verdict.balance")]);
  const series = indexSeries.filter((entry) => GROWTH_IDS.has(entry.metric));
  const overTime = drawsOverTime(series);
  // The ledger only belongs here when it compares the same two snapshots as the report; another pair would answer another question.
  const balance = pickBalance(balances);
  const ledgerHere = balance !== null && balance.frame === report.frame;

  const nBefore = num(before.changes);
  const nAfter = num(after.changes);

  const markerGroups: CohortGroup[] = [
    { id: "marked", title: "With a visible AI marker", header: "With a visible AI marker", group: marked, shareOf: "of those after the cutoff" },
    { id: "unmarked", title: "Without a visible marker", header: "Without a visible marker", group: unmarked, shareOf: "of those after the cutoff" },
    ...(hasSamePeriod
      ? [{ id: "same-period", title: "Without a marker, same period", header: "Without a visible marker (same period)", group: samePeriod, shareOf: "of those after the cutoff" }]
      : []),
  ];
  const against = comparator(cohorts);
  const compareGroup: CohortGroup | null = against
    ? {
        id: against.id,
        title: against.id === "unmarked_same_period" ? "Without a marker, same period" : "Without a visible marker",
        header: "",
        group: against.group,
        shareOf: "of those after the cutoff",
      }
    : null;

  const review = readReview(payload);
  const thinGroup = rec(cohorts.thin_review);
  const reviewedGroup = rec(cohorts.reviewed);
  const hasReviewGroups = review !== null && (num(thinGroup.n) !== null || num(reviewedGroup.n) !== null);
  // Every change in these groups has a change.review note, which review.depth writes only for a merged pull request.
  const withRecord = (group: Dict) => {
    const base = num(group.base);
    return base !== null ? `of the ${formatInt(base)} with a review record (bots left out)` : "of those with a review record (bots left out)";
  };
  const reviewGroups: [CohortGroup, CohortGroup] = [
    { id: "thin", title: "Thinly reviewed", header: "Thinly reviewed", group: thinGroup, shareOf: withRecord(thinGroup), unit: "merged pull requests" },
    { id: "reviewed", title: "Not thinly reviewed", header: "Not thinly reviewed", group: reviewedGroup, shareOf: withRecord(reviewedGroup), unit: "merged pull requests" },
  ];
  const reworkSaid = review ? reworkHeadline(thinGroup, reviewedGroup) : null;
  const head = headSnapshot(manifest);
  const findingIndex = review && head ? await getFindingIndex(repo) : null;
  const thinFindings = (findingIndex?.all ?? [])
    .filter((finding) => finding.frame === head?.frame && finding.detector === "thin_review" && !finding.notAnalysed)
    .sort((a, b) => (a.rank ?? Number.MAX_SAFE_INTEGER) - (b.rank ?? Number.MAX_SAFE_INTEGER));
  // The report counts the detector at the earlier snapshot of its pair; a checked zero there makes every head finding new.
  const thinBefore = num(rec(before.findings_by_detector).thin_review);
  const thinNewSince = thinBefore === 0 && head?.frame === pair?.to?.frame ? labels.before : "";
  const rankedAtHead = (findingIndex?.all ?? []).filter((finding) => finding.frame === head?.frame && finding.rank !== null && !finding.notAnalysed).length;

  return (
    <PageGrid>
      <PageHeader
        title={`Before and after ${month}`}
        description={`Compares the changes and the structure of the code before and after the cutoff date${review ? ", changes with a visible AI marker against those without, and how merged pull requests were reviewed." : ", and changes with a visible AI marker against those without."}`}
        meta={
          <>
            <span>cutoff {cutoff || "unknown"}</span>
            <span>
              history {formatDate(windowFrom) || "?"} to {formatDate(windowTo) || "?"}
            </span>
            {pair ? <span>snapshots {pair.label}</span> : null}
            <NoteLink repo={repo} id={report.id} title="Open the cohort report with its trace">
              <span className="font-mono">cohort.report {report.id}</span>
            </NoteLink>
          </>
        }
      />

      <Headline
        month={month}
        shifts={comparable.ok ? shifts : []}
        sentence={said.sentence}
        marker={said.marker}
        marked={{ n: num(marked.n), share: num(marked.share) }}
        changes={{ before: nBefore, after: nAfter }}
        windowFrom={windowFrom}
        cutoff={cutoff}
        windowTo={windowTo}
        firstMarked={str(marked.first_change)}
        limits={caveats.length}
      />

      {/* The Checky companion walks to the first data-checky-target of a page, so this panel stays the first one. */}
      <Panel
        data-checky-target="periods"
        title="The two periods"
        description={`before ${cutoff}: ${nBefore !== null ? plural(nBefore, "change", "changes") : "size not stated"} · after: ${nAfter !== null ? plural(nAfter, "change", "changes") : "size not stated"}`}
        info={
          <>
            Change activity is counted over the changes merged in each period ({formatDate(windowFrom) || "?"} to {cutoff}, and {cutoff} to {formatDate(windowTo) || "?"}). The periods differ in
            length, so the bars compare rates, medians and shares, never counts. Structure and findings are measured at one snapshot per period: {labels.before} stands for before,{" "}
            {labels.after} for after. 1k files means per 1000 files.
            {anyCapped
              ? ` A detector writes at most its cap of findings per snapshot, the strongest first (${capsText(rows)}). A count at the cap, or of a detector whose cap the export does not state, therefore means that many or more, and no change is computed for it.`
              : ""}
          </>
        }
        id="periods"
        flush
      >
        <div className="px-5 pb-4">
          {comparable.ok ? (
            <PeriodShifts shifts={shifts} month={month} />
          ) : (
            <p className="text-[13px] text-muted-foreground">No bars and no change are drawn: {comparable.reason}. Every number of the report is in the table.</p>
          )}
        </div>
        {/* Open when nothing is drawn above it, so the numbers are not hidden behind a click as well. */}
        <Fold summary="All numbers" count={rows.length} open={!comparable.ok} className="pb-4 [&>summary]:mx-5">
          <div className="border-t">
            <PeriodsTable rows={rows} compared={comparable.ok} />
          </div>
        </Fold>
      </Panel>

      <Panel
        id="growth"
        title="Growth across the cutoff"
        description={overTime ? "size of the code at every snapshot, the cutoff dashed" : `size of the code at ${labels.before} and at ${labels.after}`}
        info={
          overTime
            ? "Lines of code, files and references between modules at each snapshot of the export, light quarterly ones included. The chart on top sets them and the module edges on one axis, each relative to its value at the snapshot of the period before (= 100), so measures of very different size can be compared; module cycles join only from 5 at that snapshot. Every axis starts at zero, so a few percent stay a few percent. A shaded band is a restructuring found in the history. The change in each caption is measured from the snapshot of the period before."
            : "Lines of code, files and references between modules at the two snapshots of the report. Each is a count at one point in time, so the bars start at zero and are not rates of the periods."
        }
      >
        <Growth repo={repo} series={series} indexSeries={indexSeries} changepoints={points} cutoff={cutoff} baseline={pair?.fromLabel} sizes={sizeShifts(before, after)} labels={labels} comparable={comparable.ok} />
      </Panel>

      <Panel
        title="With and without a visible AI marker"
        description="changes merged after the cutoff"
        info={
          <>
            A marker can be a tool credit or a recognised AI account in a commit or pull request.
            {hasSamePeriod ? " The same-period group uses the observed dates of changes with a visible AI marker, which limits the effect of comparing different times." : ""} The groups differ in
            more than the marker, so a difference between them is an observation, not a measured effect of the marker.
          </>
        }
        id="marker"
        flush
      >
        <div className="grid min-w-0 gap-x-8 gap-y-6 px-5 pb-5 lg:grid-cols-12">
          <div className="min-w-0 lg:col-span-4">
            <MarkerFacts marked={marked} after={nAfter} month={month} />
          </div>
          {compareGroup ? (
            <CohortBars main={markerGroups[0] as CohortGroup} compare={compareGroup} noun={CHANGES} className="lg:col-span-8" />
          ) : (
            <p className="text-[13px] text-muted-foreground lg:col-span-8">The report holds no group without a marker to set the marked changes against.</p>
          )}
        </div>
        <Fold summary="All groups as a table" count={markerGroups.length} className="pb-4 [&>summary]:mx-5">
          <CohortTable groups={markerGroups} />
        </Fold>
      </Panel>

      <ReviewTrend repo={repo} review={review} cutoff={cutoff} thin={{ snapshot: head?.label ?? "head", findings: thinFindings, newSince: thinFindings[0]?.newSince || thinNewSince, rankedTotal: rankedAtHead }} />

      {review && hasReviewGroups ? (
        <Panel
          title="With and without thin review"
          description="after the cutoff, with a review record"
          info={
            <>
              The same measures as for the marker groups, for groups that need no marker. Rework still counts a later touch by any change. {coverageText(review)}
            </>
          }
          id="review-groups"
          flush
        >
          <Cohorts
            groups={reviewGroups}
            noun={PULL_REQUESTS}
            lead={
              reworkSaid ? (
                <div className="flex flex-col gap-1 border-b px-5 pb-4">
                  <p className="text-lg leading-snug font-semibold text-pretty text-foreground">{reworkSaid.sentence}</p>
                  <p className="text-[13px] text-muted-foreground">{reworkSaid.detail}</p>
                </div>
              ) : null
            }
          >
            <div className="flex flex-col gap-1 border-b px-5 py-3 text-[13px] text-muted-foreground">
              <p>{ruleText(review)}</p>
              <p>{coverageLine(review)}</p>
            </div>
          </Cohorts>
        </Panel>
      ) : null}

      <div id="caveats">
        <OpenOnHash prefix="caveats" />
        <Alert variant="warning" role="note" className="p-0">
          <details className="group/caveats">
            <summary className="flex w-full cursor-pointer list-none items-center gap-2.5 rounded-lg px-4 py-3 text-left text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/40 [&::-webkit-details-marker]:hidden">
              <TriangleAlert className="size-4 shrink-0 text-warning-strong" aria-hidden="true" />
              <span className="min-w-0 flex-1">
                <span className="font-semibold">Limits of this comparison</span>
                <span className="text-muted-foreground">
                  {" "}
                  · {caveats.length === 0 ? "the report states no caveat" : `${plural(caveats.length, "point", "points")} to keep in mind. The groups differ in more than the ${review ? "marker or the review" : "marker"}.`}
                </span>
              </span>
              <ChevronDown className="size-4 shrink-0 text-muted-foreground transition-transform group-open/caveats:rotate-180" aria-hidden="true" />
            </summary>
            <div className="flex flex-col gap-3 px-4 pb-4 pl-[42px] text-[13px]">
              {caveats.length > 0 ? (
                <ul className="flex list-disc flex-col gap-1.5 pl-4 marker:text-warning-strong">
                  {caveats.map((caveat) => (
                    <li key={caveat}>{caveat}</li>
                  ))}
                </ul>
              ) : null}
              <p className="text-muted-foreground">The comparison describes observed differences between the groups.</p>
            </div>
          </details>
        </Alert>
      </div>

      <Structure
        repo={repo}
        manifest={manifest}
        pair={pair}
        labels={labels}
        extra={ledgerHere ? { value: "ledger", label: "Better than before?", content: <VerdictLedger repo={repo} /> } : undefined}
      />
    </PageGrid>
  );
}
