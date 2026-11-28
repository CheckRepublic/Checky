import type { Metadata } from "next";
import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { DataTable, type Column } from "@/components/DataTable";
import { ModuleList } from "@/components/DriftMarks";
import { EmptyState } from "@/components/EmptyState";
import { NoteLink } from "@/components/NoteLink";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { Tiles } from "@/components/Tiles";
import { fieldLabel } from "@/components/views/values";
import { getManifest, getNotes } from "@/lib/board";
import { CANDIDATE_CAP } from "@/lib/decisions";
import { driftCounts, driftItems, listPairs, shownCount, type DriftItem } from "@/lib/drift";
import { formatDate, formatInt, githubUrl } from "@/lib/format";
import { num, rec, str, strList, type Dict } from "@/lib/payload";

import styles from "./page.module.css";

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
  notAnalysed?: { before: boolean; after: boolean };
  first: boolean;
}

function notAnalysedDetectors(period: Dict, findings: Dict): Set<string> {
  const detectors = period.detectors_not_analysed;
  // Older reports used null only for an explicit note that a check was unavailable.
  return new Set(Array.isArray(detectors) ? strList(detectors) : Object.keys(findings).filter((key) => findings[key] === null));
}

function periodRows(before: Dict, after: Dict, labels: { before: string; after: string }): PeriodRow[] {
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
    const capped = (a !== null && a >= CANDIDATE_CAP) || (b !== null && b >= CANDIDATE_CAP);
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
      <div className="stack">
        <PageHeader eyebrow="Before and after the cutoff" title={name} />
        <EmptyState title="No comparison of the two periods yet" command="checky run">
          <p>This page compares the time before and after the cutoff date of the repository. The export holds no cohort.report note.</p>
        </EmptyState>
      </div>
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
  const rows = periodRows(before, after, labels);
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
      return <span className="faint">{label}</span>;
    }
    if (finding && value >= CANDIDATE_CAP) return `${formatInt(value)} or more`;
    return show(value, row.share, beside);
  };

  const periodColumns: Column<PeriodRow>[] = [
    {
      id: "measure",
      header: "Measure",
      cell: (row) => (
        <span className={styles.measure}>
          {row.first ? <span className={styles.group}>{row.group}</span> : null}
          <span className={row.id.startsWith("findings.") ? "mono" : undefined}>{row.label}</span>
        </span>
      ),
    },
    {
      id: "before",
      header: "Before",
      numeric: true,
      cell: (row) => periodCell(row, "before"),
    },
    {
      id: "after",
      header: "After",
      numeric: true,
      cell: (row) => periodCell(row, "after"),
    },
    { id: "change", header: "Change", numeric: true, cell: (row) => <span className="muted">{row.capped ? "" : change(row.before, row.after)}</span> },
    { id: "perBefore", header: "Before per 1000 files", numeric: true, cell: (row) => show(per(row.perBefore), false, per(row.perAfter)) },
    { id: "perAfter", header: "After per 1000 files", numeric: true, cell: (row) => show(per(row.perAfter), false, per(row.perBefore)) },
    { id: "perChange", header: "Change per 1000 files", numeric: true, cell: (row) => (row.perBefore !== null && row.perAfter !== null ? <b>{change(row.perBefore, row.perAfter)}</b> : null) },
  ];

  /** One number of a group, with the size of the group next to it. */
  const known = new Set(["n", "share", "first_change", "last_change", "rework_eligible", ...COHORT_MEASURES.map((measure) => measure.key)]);
  const cohortMeasures: CohortMeasure[] = [
    ...COHORT_MEASURES,
    ...[...new Set([...Object.keys(marked), ...Object.keys(unmarked), ...Object.keys(samePeriod)])]
      .filter((key) => !known.has(key))
      .sort()
      .map((key) => ({ key, label: fieldLabel(key), hint: isShare(key) ? "share of the group" : "", share: isShare(key) })),
  ].filter((measure) => measure.key === "rework_share" || [marked, unmarked, samePeriod].some((group) => num(group[measure.key]) !== null));
  const cohortCell = (group: Dict, measure: CohortMeasure): ReactNode => {
    const value = num(group[measure.key]);
    const rework = measure.key === "rework_share";
    const n = num(rework ? group.rework_eligible : group.n);
    if (value === null && !rework) return <span className="faint">not measured</span>;
    let size = rework ? "eligible count not stated" : "group size not stated";
    if (n !== null) {
      const groupSize = `${formatInt(n)} ${rework ? "eligible changes" : "changes"}`;
      if (value === null) size = groupSize;
      else if (measure.share) size = `${formatInt(Math.round(value * n))} of ${groupSize}`;
      else size = `of ${groupSize}`;
    }
    return (
      <span className={styles.cohortValue}>
        {value === null ? <span className="faint">not measured</span> : (
          <b>{rework ? `${(value * 100).toFixed(1)}%` : measure.share ? percent(value) : show(value)}</b>
        )}
        <span className={styles.of}>{size}</span>
      </span>
    );
  };
  const cohortColumns: Column<CohortMeasure>[] = [
    {
      id: "measure",
      header: "Measure",
      cell: (measure) => (
        <span className={styles.measure}>
          <span>{measure.label}</span>
          {measure.hint ? <span className={styles.of}>{measure.hint}</span> : null}
        </span>
      ),
    },
    { id: "marked", header: "With a visible AI marker", numeric: true, cell: (measure) => cohortCell(marked, measure) },
    { id: "unmarked", header: "Without a visible marker", numeric: true, cell: (measure) => cohortCell(unmarked, measure) },
  ];
  if (hasSamePeriod) {
    cohortColumns.push({ id: "same-period", header: "Without a visible marker (same period)", numeric: true, cell: (measure) => cohortCell(samePeriod, measure) });
  }
  const cohortHead = (title: string, group: Dict) => {
    const n = num(group.n);
    const share = num(group.share);
    const first = formatDate(str(group.first_change));
    const last = formatDate(str(group.last_change));
    return (
      <div className={styles.cohort}>
        <span className={styles.cohortName}>{title}</span>
        <span className={styles.cohortN}>{n !== null ? formatInt(n) : "?"}</span>
        <span className={styles.cohortHint}>
          changes{share !== null ? `, ${percent(share)} of the changes after the cutoff` : ""}
        </span>
        {first && last ? <span className={styles.cohortDates}>{first === last ? first : `${first} to ${last}`}</span> : null}
        {n !== null && n < SMALL_GROUP ? <Chip tone="out">small group</Chip> : null}
      </div>
    );
  };

  const hotspotColumns: Column<DriftItem>[] = [
    {
      id: "file",
      header: "File",
      cell: (item) => {
        const path = str(item.measures.path);
        const url = path && pair ? githubUrl(manifest?.github, { commit: pair.toCommit, path }) : null;
        return (
          <span className={styles.fileCell}>
            <NoteLink repo={repo} id={item.note.id} className={styles.file} title={item.note.summary}>
              {path || item.title}
            </NoteLink>
            {url ? (
              <a href={url} target="_blank" rel="noreferrer" className={styles.external}>
                on GitHub
              </a>
            ) : null}
          </span>
        );
      },
    },
    { id: "before", header: `Hotspot value at ${labels.before}`, numeric: true, cell: (item) => show(num(item.measures.before), false, num(item.measures.after)) },
    { id: "after", header: `At ${labels.after}`, numeric: true, cell: (item) => show(num(item.measures.after), false, num(item.measures.before)) },
    {
      id: "commits",
      header: "Commits in twelve months",
      numeric: true,
      cell: (item) => (num(item.measures.commits_after) === null ? <span className="faint">not stated</span> : `${show(num(item.measures.commits_before))} to ${show(num(item.measures.commits_after))}`),
    },
    { id: "modules", header: "Module", cell: (item) => <span className={styles.hotspotModules}><ModuleList modules={item.modules} /></span> },
  ];

  return (
    <div className="stack">
      <PageHeader
        eyebrow="Bonus"
        title={`Before and after ${monthOf(cutoff)}`}
        meta={
          <>
            <span>cutoff {cutoff || "unknown"}</span>
            <span>
              history {formatDate(windowFrom) || "?"} to {formatDate(windowTo) || "?"}
            </span>
            {pair ? <span>snapshots {pair.label}</span> : null}
            <NoteLink repo={repo} id={report.id} title="Open the cohort report with its trace">
              cohort.report {report.id}
            </NoteLink>
          </>
        }
      />

      <Tiles
        items={[
          { label: "Changes per month", value: arrow(num(before.changes_per_month), num(after.changes_per_month)), hint: sizes },
          { label: "Median files per change", value: arrow(num(before.median_files_per_change), num(after.median_files_per_change)), hint: sizes },
          { label: "Changes in several modules", value: arrow(num(before.share_multi_module), num(after.share_multi_module), true), hint: `share of ${sizes}` },
          { label: "Module edges per 1000 files", value: edges ? arrow(per(edges.perBefore), per(edges.perAfter)) : "no data", hint: `at ${labels.before} and at ${labels.after}` },
          {
            label: "With a visible AI marker",
            value: nMarked !== null ? formatInt(nMarked) : "no data",
            hint: nMarked !== null && nUnmarked !== null ? `of ${formatInt(nMarked + nUnmarked)} changes after the cutoff, a lower bound` : undefined,
          },
        ]}
      />

      <div className="grid">
        <Panel
          title="The two periods"
          tag={`before: ${formatDate(windowFrom) || "?"} to ${cutoff}, ${nBefore !== null ? plural(nBefore, "change", "changes") : "size not stated"} · after: ${cutoff} to ${formatDate(windowTo) || "?"}, ${nAfter !== null ? plural(nAfter, "change", "changes") : "size not stated"}`}
          id="periods"
          flush
        >
          <div className={styles.periods}>
            <DataTable columns={periodColumns} rows={rows} rowKey={(row) => row.id} empty="The report holds no numbers for the two periods." />
          </div>
          <p className={styles.across}>
            <span>
              Change activity is counted over the changes merged in each period. Structure and findings are measured at one snapshot per period: {labels.before} stands for
              before, {labels.after} for after.
            </span>
            {anyCapped ? (
              <span>
                A detector writes at most {CANDIDATE_CAP} findings per snapshot, the strongest first. A count of {CANDIDATE_CAP} therefore means {CANDIDATE_CAP} or more, and no change is
                computed for it.
              </span>
            ) : null}
          </p>
        </Panel>

        <Panel title="Changes with and without a visible AI marker" tag="changes merged after the cutoff" id="marker" flush>
          <div className={hasSamePeriod ? `${styles.groups} ${styles.threeGroups}` : styles.groups}>
            {cohortHead("With a visible AI marker", marked)}
            {cohortHead("Without a visible marker", unmarked)}
            {hasSamePeriod ? cohortHead("Without a visible marker (same period)", samePeriod) : null}
          </div>
          <DataTable columns={cohortColumns} rows={cohortMeasures} rowKey={(measure) => measure.key} empty="The report holds no group measures." />
          {hasSamePeriod ? <p className={styles.across}>The same-period group uses the observed dates of changes with a visible AI marker. This limits the effect of comparing different times.</p> : null}
        </Panel>

        <Panel title="Limits of this comparison" id="caveats" span={pair ? 6 : 12}>
          {caveats.length === 0 ? (
            <p className="muted">The report states no caveat.</p>
          ) : (
            <ul className={styles.caveats}>
              {caveats.map((caveat) => (
                <li key={caveat}>{caveat}</li>
              ))}
            </ul>
          )}
          <p className={styles.wording}>
            A marker can be a tool credit or a recognised AI account in a commit or pull request. The comparison describes observed differences between the groups.
          </p>
        </Panel>

        {pair ? (
          <Panel title="Drift across the cutoff" tag={`${formatInt(total)} ${exact ? "measured" : "exported"} differences from ${pair.fromLabel} to ${pair.toLabel}`} id="drift" span={6}>
            <dl className={styles.drift}>
              <div>
                <dt>Module edges</dt>
                <dd>
                  {count("new_usage")} new, {count("edge_removed")} removed
                </dd>
              </div>
              <div>
                <dt>Edges that changed</dt>
                <dd>
                  {count("edge_weight")} in weight, {count("edge_targets")} in the imports behind them
                </dd>
              </div>
              <div>
                <dt>Module cycles</dt>
                <dd>
                  {count("cycle_added")} grew or appeared, {count("cycle_removed")} shrank or went
                  {count("cycle_merged", "cycle_split") > 0 ? `, ${count("cycle_merged")} merged, ${count("cycle_split")} split` : ""}
                </dd>
              </div>
              <div>
                <dt>Endpoints</dt>
                <dd>
                  {formatInt(count("api_added"))} added, {formatInt(count("api_removed"))} removed, {formatInt(count("api_changed"))} moved
                </dd>
              </div>
              <div>
                <dt>{exactDirections ? "Direction" : "Direction of exported items"}</dt>
                <dd>
                  {formatInt(direction("better"))} better, {formatInt(direction("worse"))} worse
                </dd>
              </div>
            </dl>
            <AppLink href={`/${repo}/drift?pair=${encodeURIComponent(pair.label)}`}>Open the drift of {pair.label}</AppLink>
          </Panel>
        ) : null}

        <Panel
          title="Emerging hotspots"
          tag={pair ? [`files whose hotspot value rose strongly from ${pair.fromLabel} to ${pair.toLabel}`, hotspotCoverage].filter(Boolean).join(" · ") : "no snapshot pair in the export for this report"}
          id="hotspots"
          flush
        >
          <DataTable columns={hotspotColumns} rows={shownHotspots} rowKey={(item) => item.note.id} empty={pair ? "No emerging hotspot is listed for this pair." : "No hotspot list for this report."} />
          {pair && hotspots.length > shownHotspots.length ? (
            <p className={styles.across}>
              <AppLink href={`/${repo}/drift?pair=${encodeURIComponent(pair.label)}&show=hotspots#hotspots`}>See the exported hotspots on the drift page</AppLink>
            </p>
          ) : null}
        </Panel>
      </div>
    </div>
  );
}
