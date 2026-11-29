import { DataTable, type Column } from "@/components/DataTable";
import { fieldLabel } from "@/components/views/values";
import { changeText } from "@/lib/cohort";
import { formatInt } from "@/lib/format";
import { num, rec, strList, type Dict } from "@/lib/payload";

import { isShare, show } from "./numbers";

/** Repo metrics of a period, as cohort.ai writes them, in the order of the table. */
const METRICS: readonly { key: string; label: string; perFiles: boolean }[] = [
  { key: "repo.files", label: "Files", perFiles: false },
  { key: "repo.loc", label: "Lines of code", perFiles: true },
  { key: "repo.modules", label: "Modules", perFiles: true },
  { key: "repo.module_edges", label: "Module edges", perFiles: true },
  { key: "repo.cross_module_refs", label: "References between modules", perFiles: true },
  { key: "repo.cycle_count", label: "Module cycles", perFiles: true },
];

/** Fields of a period that have their own rows. Any other number of a period is listed under "Other measures". */
const PERIOD_KNOWN = new Set(["changes", "changes_per_month", "median_files_per_change", "share_multi_module", "metrics", "per_1000_files", "findings_by_detector", "detectors_analysed", "detectors_not_analysed"]);

export interface PeriodRow {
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

/** The caps of the capped rows, for the explanation of the table. */
export function capsText(rows: PeriodRow[]): string {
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

export function periodRows(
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

/** Values per 1000 files are computed, so they are rounded to what can be read. */
const per = (value: number | null) => (value === null ? null : Math.abs(value) >= 100 ? Math.round(value) : Math.round(value * 100) / 100);

function periodCell(row: PeriodRow, period: "before" | "after") {
  const value = row[period];
  const beside = row[period === "before" ? "after" : "before"];
  const finding = row.id.startsWith("findings.");
  if (value === null) {
    const label = row.notAnalysed?.[period] ? "not analysed" : finding ? "no finding recorded" : "none";
    return <span className="text-faint">{label}</span>;
  }
  if (finding && atCap(value, row.caps?.[period] ?? null)) return `${formatInt(value)} or more`;
  return show(value, row.share, beside);
}

// Between periods that are not comparable (lib/cohort comparable) a change is a statement about one or two
// commits, so the change columns stay empty and only the measured values are printed.
const columns = (compared: boolean): Column<PeriodRow>[] => [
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
  { id: "before", header: "Before", numeric: true, className: "align-bottom", cell: (row) => periodCell(row, "before") },
  { id: "after", header: "After", numeric: true, className: "align-bottom", cell: (row) => periodCell(row, "after") },
  { id: "change", header: "Change", numeric: true, className: "align-bottom text-muted-foreground", cell: (row) => (row.capped || !compared ? "" : changeText(row.before, row.after)) },
  { id: "perBefore", header: "Before per 1k files", numeric: true, className: "align-bottom", cell: (row) => show(per(row.perBefore), false, per(row.perAfter)) },
  { id: "perAfter", header: "After per 1k files", numeric: true, className: "align-bottom", cell: (row) => show(per(row.perAfter), false, per(row.perBefore)) },
  {
    id: "perChange",
    header: "Change per 1k files",
    numeric: true,
    className: "align-bottom",
    cell: (row) => (compared && row.perBefore !== null && row.perAfter !== null ? <span className="font-semibold">{changeText(row.perBefore, row.perAfter)}</span> : null),
  },
];

/** Every number of the two periods, findings per detector included, with a capped count as "N or more". */
export function PeriodsTable({ rows, compared }: { rows: readonly PeriodRow[]; compared: boolean }) {
  return <DataTable columns={columns(compared)} rows={rows} rowKey={(row) => row.id} empty="The report holds no numbers for the two periods." />;
}
