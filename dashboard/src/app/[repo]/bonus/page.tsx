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
import { driftItems, listPairs, pickPair, type DriftItem, type PairInfo } from "@/lib/drift";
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
const PERIOD_KNOWN = new Set(["changes", "changes_per_month", "median_files_per_change", "share_multi_module", "metrics", "per_1000_files", "findings_by_detector"]);
/** A field that holds a share of a group, by its name. */
const isShare = (key: string) => key.startsWith("share_") || key.endsWith("_share");

/** Measures of a group of changes after the cutoff. Every one is a share of the group, except the median. */
const COHORT_MEASURES: readonly CohortMeasure[] = [
  { key: "median_files_per_change", label: "Median files per change", hint: "half of the changes touch this many files or fewer", share: false },
  { key: "share_multi_module", label: "Changes that touch several modules", hint: "share of the group", share: true },
  { key: "share_hotspot", label: "Changes that touch a hotspot file", hint: "hotspots of the later snapshot", share: true },
  { key: "rework_share", label: "Changes reworked within 14 days", hint: "a file of the change was changed again within 14 days", share: true },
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
  first: boolean;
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
  const found = [rec(before.findings_by_detector), rec(after.findings_by_detector)];
  for (const detector of [...new Set(found.flatMap((entry) => Object.keys(entry)))].sort()) {
    const a = num(found[0]?.[detector]) ?? 0;
    const b = num(found[1]?.[detector]) ?? 0;
    const capped = a >= CANDIDATE_CAP || b >= CANDIDATE_CAP;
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

/** The key pair whose two snapshots lie on both sides of the cutoff, or the one that ends at head. */
function spanning(pairs: readonly PairInfo[], cutoff: string): PairInfo | null {
  const time = Date.parse(cutoff);
  const hit = Number.isNaN(time)
    ? undefined
    : pairs.find((pair) => pair.from && pair.to && Date.parse(pair.from.date) <= time + 24 * 60 * 60 * 1000 && Date.parse(pair.to.date) >= time);
  return hit ?? pickPair(pairs);
}

export default async function BonusPage(props: PageProps<"/[repo]/bonus">) {
  const { repo } = await props.params;
  const [manifest, reports, pairs] = await Promise.all([getManifest(repo), getNotes(repo, "cohort.report"), listPairs(repo)]);
  const name = manifest?.display_name ?? repo;
  const newest = [...reports].sort((a, b) => b.valid_from.localeCompare(a.valid_from) || a.id.localeCompare(b.id))[0];

  if (!newest) {
    return (
      <div className="stack">
        <PageHeader eyebrow="Before and after the cutoff" title={name} />
        <EmptyState title="No comparison of the two periods yet" command="checky run">
          <p>This page compares the time before and after the cutoff date of the repository. The export holds no cohort.report note.</p>
        </EmptyState>
      </div>
    );
  }

  // There is one report per key pair. The page shows the one of the pair that spans the cutoff.
  const pair = spanning(pairs, str(newest.payload.cutoff));
  const report = reports.find((note) => pair !== null && note.frame === pair.frame) ?? newest;
  const payload = report.payload;
  const cutoff = str(payload.cutoff);
  const windowFrom = str(payload.window_from);
  const windowTo = str(payload.window_to);
  const before = rec(rec(payload.periods).before);
  const after = rec(rec(payload.periods).after);
  const marked = rec(rec(payload.cohorts).marked);
  const unmarked = rec(rec(payload.cohorts).unmarked);
  const caveats = strList(payload.caveats);
  const labels = { before: pair?.fromLabel ?? "the earlier snapshot", after: pair?.toLabel ?? "the later snapshot" };
  const rows = periodRows(before, after, labels);
  const anyCapped = rows.some((row) => row.capped);

  const items = pair ? await driftItems(repo, pair) : [];
  const hotspots = items.filter((item) => item.type === "hotspot_emerging");
  const count = (...types: string[]) => items.filter((item) => types.includes(item.type)).length;

  const nBefore = num(before.changes);
  const nAfter = num(after.changes);
  const nMarked = num(marked.n);
  const nUnmarked = num(unmarked.n);
  const sizes = nBefore !== null && nAfter !== null ? `${formatInt(nBefore)} changes before, ${formatInt(nAfter)} after` : "group sizes not stated";
  const arrow = (a: number | null, b: number | null, isShare = false) => (a === null && b === null ? "no data" : `${show(a, isShare, b) || "?"} to ${show(b, isShare, a) || "?"}`);
  const edges = rows.find((row) => row.id === "repo.module_edges");

  /** Values per 1000 files are computed, so they are rounded to what can be read. */
  const per = (value: number | null) => (value === null ? null : Math.abs(value) >= 100 ? Math.round(value) : Math.round(value * 100) / 100);
  const count40 = (row: PeriodRow, value: number | null) => (row.capped && value !== null && value >= CANDIDATE_CAP ? `${formatInt(value)} or more` : show(value, row.share, null));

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
      cell: (row) => (row.id.startsWith("findings.") ? count40(row, row.before) : show(row.before, row.share, row.after)) || <span className="faint">none</span>,
    },
    {
      id: "after",
      header: "After",
      numeric: true,
      cell: (row) => (row.id.startsWith("findings.") ? count40(row, row.after) : show(row.after, row.share, row.before)) || <span className="faint">none</span>,
    },
    { id: "change", header: "Change", numeric: true, cell: (row) => <span className="muted">{row.capped ? "" : change(row.before, row.after)}</span> },
    { id: "perBefore", header: "Before per 1000 files", numeric: true, cell: (row) => show(per(row.perBefore), false, per(row.perAfter)) },
    { id: "perAfter", header: "After per 1000 files", numeric: true, cell: (row) => show(per(row.perAfter), false, per(row.perBefore)) },
    { id: "perChange", header: "Change per 1000 files", numeric: true, cell: (row) => (row.perBefore !== null && row.perAfter !== null ? <b>{change(row.perBefore, row.perAfter)}</b> : null) },
  ];

  /** One number of a group, with the size of the group next to it. */
  const known = new Set(["n", "share", ...COHORT_MEASURES.map((measure) => measure.key)]);
  const cohortMeasures: CohortMeasure[] = [
    ...COHORT_MEASURES,
    ...[...new Set([...Object.keys(marked), ...Object.keys(unmarked)])]
      .filter((key) => !known.has(key))
      .sort()
      .map((key) => ({ key, label: fieldLabel(key), hint: isShare(key) ? "share of the group" : "", share: isShare(key) })),
  ].filter((measure) => num(marked[measure.key]) !== null || num(unmarked[measure.key]) !== null);
  const cohortCell = (group: Dict, measure: CohortMeasure): ReactNode => {
    const value = num(group[measure.key]);
    const n = num(group.n);
    if (value === null) return <span className="faint">not measured</span>;
    return (
      <span className={styles.cohortValue}>
        <b>{measure.share ? percent(value) : show(value)}</b>
        <span className={styles.of}>{n === null ? "group size not stated" : measure.share ? `${formatInt(Math.round(value * n))} of ${formatInt(n)} changes` : `of ${formatInt(n)} changes`}</span>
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
  const cohortHead = (title: string, group: Dict) => {
    const n = num(group.n);
    const share = num(group.share);
    return (
      <div className={styles.cohort}>
        <span className={styles.cohortName}>{title}</span>
        <span className={styles.cohortN}>{n !== null ? formatInt(n) : "?"}</span>
        <span className={styles.cohortHint}>
          changes{share !== null ? `, ${percent(share)} of the changes after the cutoff` : ""}
        </span>
        {n !== null && n < SMALL_GROUP ? <Chip tone="out">small group: a signal, not proof</Chip> : null}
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
    { id: "modules", header: "Module", cell: (item) => <ModuleList modules={item.modules} /> },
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
              before, {labels.after} for after. A difference between the two periods is not shown to be caused by anything.
            </span>
            {anyCapped ? (
              <span>
                A detector writes at most {CANDIDATE_CAP} findings per snapshot, the strongest first. A count of {CANDIDATE_CAP} therefore means {CANDIDATE_CAP} or more, and no change is
                computed for it.
              </span>
            ) : null}
          </p>
        </Panel>

        <Panel title="Changes with and without a visible AI marker" tag="changes merged after the cutoff only" span={7} id="marker" flush>
          <div className={styles.groups}>
            {cohortHead("With a visible AI marker", marked)}
            {cohortHead("Without a visible marker", unmarked)}
          </div>
          <DataTable columns={cohortColumns} rows={cohortMeasures} rowKey={(measure) => measure.key} empty="The report holds no measures for the two groups." />
        </Panel>

        <Panel title="Limits of this comparison" tag="stated by the report" span={5} id="caveats">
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
            A marker is a visible sign in a commit or pull request, such as a co-author line or a bot author. A change without a visible marker may still have used
            such a tool. The two groups differ in more than the marker, so a difference between them is a signal and not a cause.
          </p>
        </Panel>

        <Panel
          title="Emerging hotspots"
          tag={pair ? `files whose hotspot value rose strongly from ${pair.fromLabel} to ${pair.toLabel}` : "no pair of snapshots spans the cutoff"}
          id="hotspots"
          flush
        >
          <DataTable columns={hotspotColumns} rows={hotspots.slice(0, HOTSPOT_ROWS)} rowKey={(item) => item.note.id} empty="No file became a hotspot across the cutoff." />
          {pair && hotspots.length > HOTSPOT_ROWS ? (
            <p className={styles.across}>
              <span>
                The {HOTSPOT_ROWS} largest of {formatInt(hotspots.length)} emerging hotspots.
              </span>
              <AppLink href={`/${repo}/drift?pair=${encodeURIComponent(pair.label)}&show=hotspots#hotspots`}>Show all {formatInt(hotspots.length)} on the drift page</AppLink>
            </p>
          ) : null}
        </Panel>

        {pair ? (
          <Panel title="Drift across the cutoff" tag={`${formatInt(items.length)} measured differences from ${pair.fromLabel} to ${pair.toLabel}`} id="drift">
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
                </dd>
              </div>
              <div>
                <dt>Endpoints</dt>
                <dd>
                  {formatInt(count("api_added"))} added, {formatInt(count("api_removed"))} removed, {formatInt(count("api_changed"))} moved
                </dd>
              </div>
              <div>
                <dt>Direction</dt>
                <dd>
                  {items.filter((item) => item.direction === "better").length} better, {items.filter((item) => item.direction === "worse").length} worse
                </dd>
              </div>
            </dl>
            <AppLink href={`/${repo}/drift?pair=${encodeURIComponent(pair.label)}`}>Open the drift of {pair.label}</AppLink>
          </Panel>
        ) : null}
      </div>
    </div>
  );
}
