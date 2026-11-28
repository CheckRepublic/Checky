import type { Metadata } from "next";
import { ChevronDown, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { DataTable, type Column } from "@/components/DataTable";
import { ModuleList } from "@/components/DriftMarks";
import { EmptyState } from "@/components/EmptyState";
import { NoteLink } from "@/components/NoteLink";
import { PageGrid } from "@/components/PageGrid";
import { PageHeader } from "@/components/PageHeader";
import { HashTabs } from "@/components/HashTabs";
import { Panel } from "@/components/Panel";
import { StatCard } from "@/components/Tiles";
import { Alert } from "@/components/ui/alert";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { ToneBadge } from "@/components/views/ToneBadge";
import { fieldLabel } from "@/components/views/values";
import { detectorCap, getManifest, getNotes } from "@/lib/board";
import { driftCounts, driftItems, listPairs, shownCount, type DriftItem } from "@/lib/drift";
import { getFindingIndex } from "@/lib/findings";
import { formatDate, formatInt, githubUrl, headSnapshot } from "@/lib/format";
import { readReview } from "@/lib/reviewDepth";
import { cn } from "@/lib/utils";
import { num, rec, str, strList, type Dict } from "@/lib/payload";

import { coverageLine, coverageText, reworkHeadline, ReviewTrend, ruleText, thinShareTile } from "./Review";

export const metadata: Metadata = { title: "Before and after the cutoff" };

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/** "2025-03-01" -> "March 2025". */
function monthOf(date: string): string {
  const match = /^(\d{4})-(\d{2})/.exec(date);
  if (!match) return date || "the cutoff";
  return `${MONTHS[Number(match[2]) - 1] ?? ""} ${match[1]}`.trim();
}

/** Repo metrics of a period, as cohort.ai writes them, in the order of the table. */
const METRICS: readonly { key: string; label: string; perFiles: boolean }[] = [
  { key: "repo.files", label: "Files", perFiles: false },
  { key: "repo.loc", label: "Lines of code", perFiles: true },
  { key: "repo.modules", label: "Modules", perFiles: true },
  { key: "repo.module_edges", label: "Module edges", perFiles: true },
  { key: "repo.cross_module_refs", label: "References between modules", perFiles: true },
  { key: "repo.cycle_count", label: "Module cycles", perFiles: true },
];

interface CohortMeasure {
  key: string;
  label: string;
  hint: string;
  share: boolean;
}

/** Fields of a period that have their own rows. Any other number of a period is listed under "Other measures". */
const PERIOD_KNOWN = new Set(["changes", "changes_per_month", "median_files_per_change", "share_multi_module", "metrics", "per_1000_files", "findings_by_detector", "detectors_analysed", "detectors_not_analysed"]);
/** A field that holds a share of a group, by its name. */
const isShare = (key: string) => key.startsWith("share_") || key.endsWith("_share");

/** Measures of a group of changes after the cutoff. Every one is a share of the group, except the median. */
const COHORT_MEASURES: readonly CohortMeasure[] = [
  { key: "median_files_per_change", label: "Median files per change", hint: "half of the changes touch this many files or fewer", share: false },
  { key: "share_multi_module", label: "Changes that touch several modules", hint: "share of the group", share: true },
  { key: "share_hotspot", label: "Changes that touch a hotspot file", hint: "hotspots of the later snapshot", share: true },
  { key: "rework_share", label: "Changes reworked within 14 days", hint: "a later change touched a file within 14 days", share: true },
];

/** Hotspot rows on this page. The drift page lists all of them. */
const HOTSPOT_ROWS = 10;
/** A group below this size gets a remark: its shares move a lot with a few changes. */
const SMALL_GROUP = 100;

const percent = (share: number) => `${(share * 100).toFixed(share * 100 >= 10 ? 0 : 1)}%`;

/** Decimals a number needs, at most two. */
function decimalsOf(value: number | null): number {
  if (value === null || Number.isInteger(value)) return 0;
  return Number.isInteger(Math.round(value * 100) / 10) ? 1 : 2;
}

/** A number for a table cell. Numbers that stand next to each other get the same decimals. */
function show(value: number | null, isShare = false, beside: number | null = null): string {
  if (value === null) return "";
  if (isShare) return percent(value);
  const decimals = Math.abs(value) >= 1000 ? 0 : Math.max(decimalsOf(value), decimalsOf(beside));
  return value.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

function change(before: number | null, after: number | null): string {
  if (before === null || after === null) return "";
  if (before === 0) return after === 0 ? "0%" : "new";
  const rounded = Math.round(((after - before) / Math.abs(before)) * 100);
  return `${rounded > 0 ? "+" : ""}${rounded}%`;
}

const plural = (count: number, one: string, many: string) => `${formatInt(count)} ${count === 1 ? one : many}`;

/** A group of changes after the cutoff, as cohort.ai writes it, with how the page names it. */
interface CohortGroup {
  id: string;
  /** Over the size of the group. */
  title: string;
  /** Over its column of the table. */
  header: string;
  group: Dict;
  /** What `share` is a share of, after the percentage: "of those after the cutoff". */
  shareOf: string;
  /** What the group counts, after its size: "changes" or "merged pull requests". */
  unit?: string;
}

const COHORT_KNOWN = new Set(["n", "share", "base", "first_change", "last_change", "rework_eligible", ...COHORT_MEASURES.map((measure) => measure.key)]);

/** The measures of some groups: the known ones first, then any other number under its field name. */
function cohortMeasures(groups: readonly CohortGroup[]): CohortMeasure[] {
  return [
    ...COHORT_MEASURES,
    ...[...new Set(groups.flatMap((entry) => Object.keys(entry.group)))]
      .filter((key) => !COHORT_KNOWN.has(key))
      .sort()
      .map((key) => ({ key, label: fieldLabel(key), hint: isShare(key) ? "share of the group" : "", share: isShare(key) })),
  ].filter((measure) => measure.key === "rework_share" || groups.some((entry) => num(entry.group[measure.key]) !== null));
}

/** One number of a group, with the size of the group next to it. */
function cohortCell(group: Dict, measure: CohortMeasure, noun: Noun): ReactNode {
  const value = num(group[measure.key]);
  const rework = measure.key === "rework_share";
  const n = num(rework ? group.rework_eligible : group.n);
  if (value === null && !rework) return <span className="text-faint">not measured</span>;
  let size = rework ? "eligible count not stated" : "group size not stated";
  if (n !== null) {
    const groupSize = `${formatInt(n)} ${rework ? `eligible ${noun.plural}` : noun.plural}`;
    if (value === null) size = groupSize;
    else if (measure.share) size = `${formatInt(Math.round(value * n))} of ${groupSize}`;
    else size = `of ${groupSize}`;
  }
  return (
    <span className="inline-flex flex-col items-end gap-px">
      {value === null ? (
        <span className="text-faint">not measured</span>
      ) : (
        <span className="font-semibold">{rework ? `${(value * 100).toFixed(1)}%` : measure.share ? percent(value) : show(value)}</span>
      )}
      <span className="font-sans text-xs whitespace-normal text-faint">{size}</span>
    </span>
  );
}

function cohortColumns(groups: readonly CohortGroup[], noun: Noun): Column<CohortMeasure>[] {
  return [
    {
      id: "measure",
      header: "Measure",
      cell: (measure) => (
        <span className="flex flex-col gap-0.5">
          <span>{measure.label}</span>
          {measure.hint ? <span className="text-xs text-faint">{measure.hint}</span> : null}
        </span>
      ),
    },
    ...groups.map((entry): Column<CohortMeasure> => ({ id: entry.id, header: entry.header, numeric: true, cell: (measure) => cohortCell(entry.group, measure, noun) })),
  ];
}

function CohortHead({ title, group, shareOf, unit = "changes" }: CohortGroup) {
  const n = num(group.n);
  const share = num(group.share);
  const first = formatDate(str(group.first_change));
  const last = formatDate(str(group.last_change));
  return (
    <div className="flex flex-col gap-0.5 px-5 py-4 not-first:border-t sm:not-first:border-t-0 sm:not-first:border-l">
      <span className="text-[13px] text-muted-foreground">{title}</span>
      <span className="text-[22px] leading-tight font-semibold tabular-nums">{n !== null ? formatInt(n) : "?"}</span>
      <span className="text-xs text-muted-foreground">
        {unit}
        {share !== null ? `, ${percent(share)} ${shareOf}` : ""}
      </span>
      {first && last ? <span className="text-xs text-faint">{first === last ? first : `${first} to ${last}`}</span> : null}
      {n !== null && n < SMALL_GROUP ? (
        <ToneBadge tone="warn" className="mt-1 text-xs">
          small group
        </ToneBadge>
      ) : null}
    </div>
  );
}

/** What the groups of a panel are made of: the measures name it in their labels and under each value. */
interface Noun {
  singular: string;
  plural: string;
}

const CHANGES: Noun = { singular: "change", plural: "changes" };
const PULL_REQUESTS: Noun = { singular: "pull request", plural: "pull requests" };

/** The measure labels of COHORT_MEASURES, said of another noun than "change". */
function measuresOf(measures: readonly CohortMeasure[], noun: Noun): CohortMeasure[] {
  if (noun === CHANGES) return [...measures];
  const capital = noun.plural.charAt(0).toUpperCase() + noun.plural.slice(1);
  return measures.map((measure) => ({
    ...measure,
    label: measure.label.replace(/^Changes\b/, capital).replace(/\bper change$/, `per ${noun.singular}`),
    hint: measure.hint.replace(/\bthe changes\b/, `the ${noun.plural}`),
  }));
}

/** The sizes of some groups side by side, then their measures as a table. `lead` comes first, `children` after the sizes. */
function Cohorts({ groups, noun = CHANGES, lead, children }: { groups: readonly CohortGroup[]; noun?: Noun; lead?: ReactNode; children?: ReactNode }) {
  return (
    <>
      {lead}
      <div className={cn("grid border-b", groups.length === 3 ? "grid-cols-1 sm:grid-cols-3" : "grid-cols-1 sm:grid-cols-2")}>
        {groups.map((entry) => (
          <CohortHead key={entry.id} {...entry} />
        ))}
      </div>
      {children}
      <DataTable columns={cohortColumns(groups, noun)} rows={measuresOf(cohortMeasures(groups), noun)} rowKey={(measure) => measure.key} empty="The report holds no group measures." />
    </>
  );
}

interface PeriodRow {
  id: string;
  group: string;
  label: string;
  before: number | null;
  after: number | null;
  perBefore: number | null;
  perAfter: number | null;
  share: boolean;
  /** A count of findings can sit at the cap of its detector: then it is a lower bound. */
  capped: boolean;
  /** The cap the detector ran with at the snapshot of each period; null: not known (docs/adr/0246). */
  caps?: { before: number | null; after: number | null };
  notAnalysed?: { before: boolean; after: boolean };
  first: boolean;
}

/** The caps of the capped rows, for the explanation below the table. */
function capsText(rows: PeriodRow[]): string {
  const caps = [...new Set(rows.filter((row) => row.capped).flatMap((row) => [row.caps?.before, row.caps?.after]))];
  const known = caps.filter((cap): cap is number => typeof cap === "number").sort((a, b) => a - b);
  return known.length > 0 ? `here ${known.map((cap) => formatInt(cap)).join(" or ")}` : "not stated in this export";
}

function notAnalysedDetectors(period: Dict, findings: Dict): Set<string> {
  const detectors = period.detectors_not_analysed;
  // Older reports used null only for an explicit note that a check was unavailable.
  return new Set(Array.isArray(detectors) ? strList(detectors) : Object.keys(findings).filter((key) => findings[key] === null));
}

/** Whether a count of findings may be cut by the cap of its detector: at the cap, or the cap is not known. */
const atCap = (count: number | null, cap: number | null) => count !== null && count > 0 && (cap === null || count >= cap);

function periodRows(
  before: Dict,
  after: Dict,
  labels: { before: string; after: string },
  capOf: (period: "before" | "after", detector: string) => number | null,
): PeriodRow[] {
  const rows: Omit<PeriodRow, "first">[] = [];
  const plain = (key: string, label: string, share = false) => {
    const a = num(before[key]);
    const b = num(after[key]);
    if (a === null && b === null) return;
    rows.push({ id: key, group: "Changes merged in the period", label, before: a, after: b, perBefore: null, perAfter: null, share, capped: false });
  };
  plain("changes", "Changes");
  plain("changes_per_month", "Changes per month");
  plain("median_files_per_change", "Median files per change");
  plain("share_multi_module", "Changes that touch several modules", true);

  const structure = `Structure at ${labels.before} and at ${labels.after}`;
  for (const metric of METRICS) {
    const a = num(rec(before.metrics)[metric.key]);
    const b = num(rec(after.metrics)[metric.key]);
    if (a === null && b === null) continue;
    rows.push({
      id: metric.key,
      group: structure,
      label: metric.label,
      before: a,
      after: b,
      perBefore: metric.perFiles ? num(rec(before.per_1000_files)[metric.key]) : null,
      perAfter: metric.perFiles ? num(rec(after.per_1000_files)[metric.key]) : null,
      share: false,
      capped: false,
    });
  }

  const filesBefore = num(rec(before.metrics)["repo.files"]);
  const filesAfter = num(rec(after.metrics)["repo.files"]);
  const per = (count: number | null, files: number | null) => (count !== null && files !== null && files > 0 ? (count / files) * 1000 : null);
  const foundBefore = rec(before.findings_by_detector);
  const foundAfter = rec(after.findings_by_detector);
  const notAnalysedBefore = notAnalysedDetectors(before, foundBefore);
  const notAnalysedAfter = notAnalysedDetectors(after, foundAfter);
  for (const detector of [...new Set([...Object.keys(foundBefore), ...Object.keys(foundAfter)])].sort()) {
    const a = num(foundBefore[detector]);
    const b = num(foundAfter[detector]);
    const caps = { before: capOf("before", detector), after: capOf("after", detector) };
    const capped = atCap(a, caps.before) || atCap(b, caps.after);
    rows.push({
      id: `findings.${detector}`,
      group: `Findings at ${labels.before} and at ${labels.after}, per detector`,
      label: detector,
      before: a,
      after: b,
      // a capped count is a lower bound, so a rate per 1000 files would state more than was measured
      perBefore: capped ? null : per(a, filesBefore),
      perAfter: capped ? null : per(b, filesAfter),
      share: false,
      capped,
      caps,
      notAnalysed: { before: notAnalysedBefore.has(detector), after: notAnalysedAfter.has(detector) },
    });
  }
  // A measure the page does not know yet still shows, under its field name.
  for (const key of [...new Set([...Object.keys(before), ...Object.keys(after)])].filter((name) => !PERIOD_KNOWN.has(name)).sort()) {
    const a = num(before[key]);
    const b = num(after[key]);
    if (a === null && b === null) continue;
    rows.push({ id: `other.${key}`, group: "Other measures", label: fieldLabel(key), before: a, after: b, perBefore: null, perAfter: null, share: isShare(key), capped: false });
  }
  return rows.map((row, index) => ({ ...row, first: index === 0 || rows[index - 1]?.group !== row.group }));
}

export default async function BonusPage(props: PageProps<"/[repo]/bonus">) {
  const { repo } = await props.params;
  const [manifest, reports, pairs] = await Promise.all([getManifest(repo), getNotes(repo, "cohort.report"), listPairs(repo)]);
  const name = manifest?.display_name ?? repo;
  const byFrame = new Map(pairs.map((pair) => [pair.frame, pair]));
  const report = [...reports]
    .sort((a, b) => b.valid_from.localeCompare(a.valid_from) || a.id.localeCompare(b.id))
    .find((note) => {
      const pair = byFrame.get(note.frame);
      if (!pair?.from || !pair.to) return true;
      const cutoff = Date.parse(str(note.payload.cutoff));
      return Date.parse(pair.from.date) < cutoff && cutoff <= Date.parse(pair.to.date);
    });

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

  const pair = byFrame.get(report.frame);
  const payload = report.payload;
  const cutoff = str(payload.cutoff);
  const windowFrom = str(payload.window_from);
  const windowTo = str(payload.window_to);
  const before = rec(rec(payload.periods).before);
  const after = rec(rec(payload.periods).after);
  const marked = rec(rec(payload.cohorts).marked);
  const unmarked = rec(rec(payload.cohorts).unmarked);
  const samePeriod = rec(rec(payload.cohorts).unmarked_same_period);
  const hasSamePeriod = num(samePeriod.n) !== null;
  const caveats = strList(payload.caveats);
  const labels = { before: pair?.fromLabel ?? "the earlier snapshot", after: pair?.toLabel ?? "the later snapshot" };
  // the snapshot of each period, as the cohort report names it: its frame key is "snap:" and 12 signs of the commit
  const frames = { before: `snap:${str(payload.commit_from).slice(0, 12)}`, after: `snap:${str(payload.commit).slice(0, 12)}` };
  const rows = periodRows(before, after, labels, (period, detector) => detectorCap(manifest, frames[period], detector));
  const anyCapped = rows.some((row) => row.capped);

  const items = pair ? await driftItems(repo, pair) : [];
  const hotspots = items.filter((item) => item.type === "hotspot_emerging");
  const { count, direction, exact, exactDirections, total } = driftCounts(manifest, pair ?? null, items);
  const hotspotTotal = count("hotspot_emerging");
  const shownHotspots = hotspots.slice(0, HOTSPOT_ROWS);
  const hotspotCoverage = shownCount(shownHotspots.length, hotspotTotal);

  const nBefore = num(before.changes);
  const nAfter = num(after.changes);
  const nMarked = num(marked.n);
  const nUnmarked = num(unmarked.n);
  const sizes = nBefore !== null && nAfter !== null ? `${formatInt(nBefore)} changes before, ${formatInt(nAfter)} after` : "group sizes not stated";
  const arrow = (a: number | null, b: number | null, isShare = false) => (a === null && b === null ? "no data" : `${show(a, isShare, b) || "?"} to ${show(b, isShare, a) || "?"}`);
  const edges = rows.find((row) => row.id === "repo.module_edges");

  /** Values per 1000 files are computed, so they are rounded to what can be read. */
  const per = (value: number | null) => (value === null ? null : Math.abs(value) >= 100 ? Math.round(value) : Math.round(value * 100) / 100);
  const periodCell = (row: PeriodRow, period: "before" | "after") => {
    const value = row[period];
    const beside = row[period === "before" ? "after" : "before"];
    const finding = row.id.startsWith("findings.");
    if (value === null) {
      const label = row.notAnalysed?.[period] ? "not analysed" : finding ? "no finding recorded" : "none";
      return <span className="text-faint">{label}</span>;
    }
    if (finding && atCap(value, row.caps?.[period] ?? null)) return `${formatInt(value)} or more`;
    return show(value, row.share, beside);
  };

  const periodColumns: Column<PeriodRow>[] = [
    {
      id: "measure",
      header: "Measure",
      cell: (row) => (
        <span className="flex flex-col gap-0.5">
          {row.first ? <span className="mt-1 text-xs font-medium text-muted-foreground">{row.group}</span> : null}
          <span className={row.id.startsWith("findings.") ? "font-mono" : undefined}>{row.label}</span>
        </span>
      ),
      className: "align-bottom",
    },
    {
      id: "before",
      header: "Before",
      numeric: true,
      className: "align-bottom",
      cell: (row) => periodCell(row, "before"),
    },
    {
      id: "after",
      header: "After",
      numeric: true,
      className: "align-bottom",
      cell: (row) => periodCell(row, "after"),
    },
    { id: "change", header: "Change", numeric: true, className: "align-bottom text-muted-foreground", cell: (row) => (row.capped ? "" : change(row.before, row.after)) },
    { id: "perBefore", header: "Before per 1k files", numeric: true, className: "align-bottom", cell: (row) => show(per(row.perBefore), false, per(row.perAfter)) },
    { id: "perAfter", header: "After per 1k files", numeric: true, className: "align-bottom", cell: (row) => show(per(row.perAfter), false, per(row.perBefore)) },
    {
      id: "perChange",
      header: "Change per 1k files",
      numeric: true,
      className: "align-bottom",
      cell: (row) => (row.perBefore !== null && row.perAfter !== null ? <span className="font-semibold">{change(row.perBefore, row.perAfter)}</span> : null),
    },
  ];

  const markerGroups: CohortGroup[] = [
    { id: "marked", title: "With a visible AI marker", header: "With a visible AI marker", group: marked, shareOf: "of those after the cutoff" },
    { id: "unmarked", title: "Without a visible marker", header: "Without a visible marker", group: unmarked, shareOf: "of those after the cutoff" },
    ...(hasSamePeriod
      ? [{ id: "same-period", title: "Without a marker, same period", header: "Without a visible marker (same period)", group: samePeriod, shareOf: "of those after the cutoff" }]
      : []),
  ];

  const review = readReview(payload);
  const thinGroup = rec(rec(payload.cohorts).thin_review);
  const reviewedGroup = rec(rec(payload.cohorts).reviewed);
  const hasReviewGroups = review !== null && (num(thinGroup.n) !== null || num(reviewedGroup.n) !== null);
  // Every change in these groups has a change.review note, which review.depth writes only for a merged pull request.
  const withRecord = (group: Dict) => {
    const base = num(group.base);
    return base !== null ? `of the ${formatInt(base)} with a review record (bots left out)` : "of those with a review record (bots left out)";
  };
  const reviewGroups: CohortGroup[] = [
    { id: "thin", title: "Thinly reviewed", header: "Thinly reviewed", group: thinGroup, shareOf: withRecord(thinGroup), unit: "merged pull requests" },
    { id: "reviewed", title: "Not thinly reviewed", header: "Not thinly reviewed", group: reviewedGroup, shareOf: withRecord(reviewedGroup), unit: "merged pull requests" },
  ];
  const reworkSaid = review ? reworkHeadline(thinGroup, reviewedGroup) : null;
  const thinTile = review ? thinShareTile(review) : null;
  const head = headSnapshot(manifest);
  const findingIndex = review && head ? await getFindingIndex(repo) : null;
  const thinFindings = (findingIndex?.all ?? [])
    .filter((finding) => finding.frame === head?.frame && finding.detector === "thin_review" && !finding.notAnalysed)
    .sort((a, b) => (a.rank ?? Number.MAX_SAFE_INTEGER) - (b.rank ?? Number.MAX_SAFE_INTEGER));
  // The report counts the detector at the earlier snapshot of its pair; a checked zero there makes every head finding new.
  const thinBefore = num(rec(before.findings_by_detector).thin_review);
  const thinNewSince = thinBefore === 0 && head?.frame === pair?.to?.frame ? labels.before : "";
  const rankedAtHead = (findingIndex?.all ?? []).filter((finding) => finding.frame === head?.frame && finding.rank !== null && !finding.notAnalysed).length;

  const hotspotColumns: Column<DriftItem>[] = [
    {
      id: "file",
      header: "File",
      cell: (item) => {
        const path = str(item.measures.path);
        const url = path && pair ? githubUrl(manifest?.github, { commit: pair.toCommit, path }) : null;
        return (
          <span className="flex min-w-[min(400px,50vw)] flex-wrap items-baseline gap-x-3 gap-y-0.5">
            <NoteLink repo={repo} id={item.note.id} className="inline-block font-mono text-xs [overflow-wrap:anywhere]" title={item.note.summary}>
              {path || item.title}
            </NoteLink>
            {url ? (
              <a href={url} target="_blank" rel="noreferrer" className="text-xs whitespace-nowrap">
                on GitHub
              </a>
            ) : null}
          </span>
        );
      },
    },
    { id: "before", header: `Value at ${labels.before}`, numeric: true, cell: (item) => show(num(item.measures.before), false, num(item.measures.after)) },
    { id: "after", header: `Value at ${labels.after}`, numeric: true, cell: (item) => show(num(item.measures.after), false, num(item.measures.before)) },
    {
      id: "commits",
      header: "Commits per year",
      numeric: true,
      cell: (item) => (num(item.measures.commits_after) === null ? <span className="text-faint">not stated</span> : `${show(num(item.measures.commits_before))} to ${show(num(item.measures.commits_after))}`),
    },
    { id: "modules", header: "Module", cell: (item) => <ModuleList modules={item.modules} /> },
  ];

  const drift = pair ? (
    <div id="drift" className="flex flex-col gap-3 rounded-lg bg-card p-5 shadow-card">
      <p className="text-[13px] text-muted-foreground">
        {formatInt(total)} {exact ? "measured" : "exported"} differences from {pair.fromLabel} to {pair.toLabel}
      </p>
      <dl className="grid grid-cols-1 gap-x-8 text-[13px] sm:grid-cols-2">
        {[
          ["Module edges", `${count("new_usage")} new, ${count("edge_removed")} removed`],
          ["Edges that changed", `${count("edge_weight")} in weight, ${count("edge_targets")} in the imports behind them`],
          [
            "Module cycles",
            `${count("cycle_added")} grew or appeared, ${count("cycle_removed")} shrank or went${count("cycle_merged", "cycle_split") > 0 ? `, ${count("cycle_merged")} merged, ${count("cycle_split")} split` : ""}`,
          ],
          [
            "Endpoints",
            `${formatInt(count("api_added"))} added, ${formatInt(count("api_removed"))} removed, ${formatInt(count("api_path_changed"))} with another path, ${formatInt(count("api_changed"))} moved`,
          ],
        ].map(([term, text]) => (
          <div key={term} className="flex items-baseline justify-between gap-4 border-b py-2">
            <dt className="shrink-0 text-muted-foreground">{term}</dt>
            <dd className="text-right">{text}</dd>
          </div>
        ))}
        <div className="flex items-baseline justify-between gap-4 border-b py-2">
          <dt className="shrink-0 text-muted-foreground">{exactDirections ? "Direction" : "Direction of exported items"}</dt>
          <dd className="flex items-baseline gap-4">
            <ToneBadge tone="green">{formatInt(direction("better"))} better</ToneBadge>
            <ToneBadge tone="red">{formatInt(direction("worse"))} worse</ToneBadge>
          </dd>
        </div>
      </dl>
      <AppLink href={`/${repo}/drift?pair=${encodeURIComponent(pair.label)}`} className="text-[13px]">
        Open the drift of {pair.label}
      </AppLink>
    </div>
  ) : null;

  const hotspotsView = (
    <div id="hotspots" className="overflow-hidden rounded-lg bg-card shadow-card">
      <p className="px-5 pt-4 pb-2 text-[13px] text-muted-foreground">
        {pair ? [`Files whose hotspot value rose strongly from ${pair.fromLabel} to ${pair.toLabel}`, hotspotCoverage].filter(Boolean).join(" · ") : "No snapshot pair in the export for this report."}
      </p>
      <DataTable columns={hotspotColumns} rows={shownHotspots} rowKey={(item) => item.note.id} empty={pair ? "No emerging hotspot is listed for this pair." : "No hotspot list for this report."} />
      {pair && hotspots.length > shownHotspots.length ? (
        <p className="border-t px-5 py-3 text-[13px]">
          <AppLink href={`/${repo}/drift?pair=${encodeURIComponent(pair.label)}&show=hotspots#hotspots`}>See the exported hotspots on the drift page</AppLink>
        </p>
      ) : null}
    </div>
  );

  return (
    <PageGrid>
      <PageHeader
        title={`Before and after ${monthOf(cutoff)}`}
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

      {/* Six tiles fit one row of a wide screen only below 13rem each; five keep the wider tiles. */}
      <div className={cn("grid gap-4", thinTile ? "grid-cols-[repeat(auto-fit,minmax(min(100%,11rem),1fr))]" : "grid-cols-[repeat(auto-fit,minmax(min(100%,13rem),1fr))]")}>
        {[
          { label: "Changes per month", value: arrow(num(before.changes_per_month), num(after.changes_per_month)), hint: "before to after", info: sizes },
          { label: "Median files per change", value: arrow(num(before.median_files_per_change), num(after.median_files_per_change)), hint: "before to after", info: sizes },
          { label: "Cross-module changes", value: arrow(num(before.share_multi_module), num(after.share_multi_module), true), hint: "share, before to after", info: `Share of the changes in each period: ${sizes}.` },
          {
            label: "Module edges per 1k files",
            value: edges ? arrow(per(edges.perBefore), per(edges.perAfter)) : "no data",
            hint: "before to after",
            info: `Measured at ${labels.before} and at ${labels.after}.`,
          },
          {
            label: "With an AI marker",
            value: nMarked !== null ? formatInt(nMarked) : "no data",
            hint: nMarked !== null && nUnmarked !== null ? `of ${formatInt(nMarked + nUnmarked)} changes after the cutoff` : undefined,
            info: "Changes with a visible AI marker. This is a lower bound: a change can use AI without leaving a marker.",
          },
          ...(thinTile ? [thinTile] : []),
        ].map((item) => (
          <StatCard key={item.label} {...item} className={thinTile ? "[&>dd:nth-of-type(1)]:text-xl" : "[&>dd:nth-of-type(1)]:text-2xl"} />
        ))}
      </div>

      <Panel
        data-checky-target="periods"
        title="The two periods"
        description={`before ${cutoff}: ${nBefore !== null ? plural(nBefore, "change", "changes") : "size not stated"} · after: ${nAfter !== null ? plural(nAfter, "change", "changes") : "size not stated"}`}
        info={
          <>
            Change activity is counted over the changes merged in each period ({formatDate(windowFrom) || "?"} to {cutoff}, and {cutoff} to {formatDate(windowTo) || "?"}). Structure and
            findings are measured at one snapshot per period: {labels.before} stands for before, {labels.after} for after. 1k files means per 1000 files.
            {anyCapped
              ? ` A detector writes at most its cap of findings per snapshot, the strongest first (${capsText(rows)}). A count at the cap, or of a detector whose cap the export does not state, therefore means that many or more, and no change is computed for it.`
              : ""}
          </>
        }
        id="periods"
        flush
      >
        <DataTable
          columns={periodColumns}
          rows={rows}
          rowKey={(row) => row.id}
          empty="The report holds no numbers for the two periods."
        />
      </Panel>

      <Panel
        title="With and without a visible AI marker"
        description="changes merged after the cutoff"
        info={
          <>
            A marker can be a tool credit or a recognised AI account in a commit or pull request.
            {hasSamePeriod ? " The same-period group uses the observed dates of changes with a visible AI marker, which limits the effect of comparing different times." : ""}
          </>
        }
        id="marker"
        flush
      >
        <Cohorts groups={markerGroups} />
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

      <Collapsible id="caveats">
        <Alert variant="warning" role="note" className="p-0">
          <CollapsibleTrigger className="group/caveats flex w-full items-center gap-2.5 rounded-lg px-4 py-3 text-left text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/40">
            <TriangleAlert className="size-4 shrink-0 text-warning-strong" aria-hidden="true" />
            <span className="min-w-0 flex-1">
              <span className="font-semibold">Limits of this comparison</span>
              <span className="text-muted-foreground">
                {" "}
                · {caveats.length === 0 ? "the report states no caveat" : `${plural(caveats.length, "point", "points")} to keep in mind. The groups differ in more than the ${review ? "marker or the review" : "marker"}.`}
              </span>
            </span>
            <ChevronDown className="size-4 shrink-0 text-muted-foreground transition-transform group-data-[state=open]/caveats:rotate-180" aria-hidden="true" />
          </CollapsibleTrigger>
          <CollapsibleContent>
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
          </CollapsibleContent>
        </Alert>
      </Collapsible>

      {pair ? (
        <HashTabs
          label="Drift and hotspots"
          tabs={[
            { value: "drift", label: "Drift across the cutoff", count: formatInt(total), content: drift },
            { value: "hotspots", label: "Emerging hotspots", count: formatInt(hotspotTotal), content: hotspotsView },
          ]}
        />
      ) : (
        <div>{hotspotsView}</div>
      )}
    </PageGrid>
  );
}
