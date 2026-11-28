import { Fragment } from "react";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { DataTable, type Column } from "@/components/DataTable";
import { MascotCallout } from "@/components/MascotCallout";
import { NoteLink } from "@/components/NoteLink";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { PayloadView } from "@/components/PayloadView";
import { ThinkerChip } from "@/components/ThinkerChip";
import { getManifest, getNoteIndex, getNotes } from "@/lib/board";
import { getFindingIndex, getFindings, type Finding } from "@/lib/findings";
import { formatDate, shortCommit, thinkerTypes } from "@/lib/format";
import { getModuleGraph } from "@/lib/graph";
import { findingHref, findingsHref, mapHref, moduleHref } from "@/lib/links";
import { MASCOT_MOODS, type MascotMood } from "@/lib/mascot";
import { personaInfo, type Persona } from "@/lib/persona";
import { pickSnapshot, previousSnapshot } from "@/lib/snapshots";
import type { Manifest, Note, Snapshot } from "@/lib/types";

import styles from "./Briefing.module.css";
import { FindingList } from "./FindingList";
import { JudgmentView } from "./JudgmentView";
import { formatMeasure, Measures } from "./Measures";
import { ModuleMap } from "./ModuleMap";
import { ParamSelect } from "./ParamSelect";
import { ScoreFactors } from "./ScoreFactors";
import { ToneBadge, type BadgeTone } from "./ToneBadge";

const MAX_FIX_FIRST = 10;

/** What one finding of a detector is called, singular and plural, for "and 12 more hotspots". */
const DETECTOR_NOUN: Record<string, [string, string]> = {
  "cycle.file": ["file cycle", "file cycles"],
  "cycle.module": ["module cycle", "module cycles"],
  duplicates: ["duplicate", "duplicates"],
  hidden_coupling: ["hidden coupling", "hidden couplings"],
  hotspot: ["hotspot", "hotspots"],
  hub: ["hub", "hubs"],
  knowledge_island: ["knowledge island", "knowledge islands"],
  new_usage: ["new usage", "new usages"],
  oversized_component: ["oversized component", "oversized components"],
  rule_violation: ["rule violation", "rule violations"],
  scanner: ["scanner finding", "scanner findings"],
  unstable_dependency: ["unstable dependency", "unstable dependencies"],
  untested_hotspot: ["untested hotspot", "untested hotspots"],
};

function detectorNoun(detector: string, count: number): string {
  const noun = DETECTOR_NOUN[detector];
  if (noun) return count === 1 ? noun[0] : noun[1];
  return `${detector.replace(/[._]/g, " ")} ${count === 1 ? "finding" : "findings"}`;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const text = (value: unknown): string => (typeof value === "string" ? value : "");

/** The briefing note of a persona for the newest snapshot, or null. */
export async function getBriefing(repo: string, persona: Persona): Promise<{ note: Note; snapshot: Snapshot | null; manifest: Manifest | null } | null> {
  const [manifest, notes] = await Promise.all([getManifest(repo), getNotes(repo, "briefing")]);
  const snapshot = pickSnapshot(manifest);
  const mine = notes.filter((note) => note.payload.persona === persona && note.status !== "rejected" && note.status !== "superseded");
  const note = snapshot
    ? (mine.find((entry) => entry.frame === snapshot.frame) ?? mine.find((entry) => entry.payload.snapshot === snapshot.label))
    : mine.at(-1);
  return note ? { note, snapshot, manifest } : null;
}

// ---------------------------------------------------------------------------
// Fix first
// ---------------------------------------------------------------------------

interface Entry {
  /** Place in this list, 1 first. */
  position: number;
  finding: Finding;
}

function FixFirstCard({
  repo,
  entry,
  snapshot,
  notes,
  warning = false,
}: {
  repo: string;
  entry: Entry;
  snapshot?: string;
  notes: ReadonlyMap<string, Note>;
  /** Draws the card as a warning for a reader who is new to the code. */
  warning?: boolean;
}) {
  const { finding, position } = entry;
  return (
    <article className={`${styles.card} ${warning ? styles.warningCard : ""}`}>
      <header className={styles.cardHead}>
        <span className={styles.position}>{position}</span>
        <div className={styles.cardTitle}>
          <h3>
            <AppLink href={findingHref(repo, finding.id)}>{finding.title}</AppLink>
          </h3>
          <div className={styles.cardMeta}>
            {finding.detector ? <Chip tone="det" title="Detector: deterministic, no model involved">{finding.detector}</Chip> : null}
            {warning ? <ToneBadge tone="warn">handle with care</ToneBadge> : null}
            {finding.category ? <span>{finding.category.replace(/_/g, " ")}</span> : null}
            {finding.rank !== null && finding.rank !== position ? <span className={styles.overall}>rank {finding.rank} of all findings</span> : null}
            {finding.modules.length > 0 ? (
              <span className={styles.modules}>
                {finding.modules.slice(0, 5).map((name) => (
                  <AppLink key={name} href={moduleHref(repo, name, snapshot)}>
                    {name}
                  </AppLink>
                ))}
                {finding.modules.length > 5 ? <span className="faint">+{finding.modules.length - 5}</span> : null}
              </span>
            ) : null}
            {finding.ranked ? <NoteLink repo={repo} id={finding.ranked.id} className={styles.noteId} /> : null}
          </div>
        </div>
        <div className={styles.buttons}>
          {finding.modules.length > 0 ? (
            <AppLink href={mapHref(repo, { snapshot, highlight: finding.modules })} className={styles.button}>
              Show in graph
            </AppLink>
          ) : null}
          <AppLink href={findingHref(repo, finding.id, "code")} className={`${styles.button} ${styles.primary}`}>
            Show code
          </AppLink>
        </div>
      </header>

      <div className={styles.cardBody}>
        <section className={styles.part}>
          <h4 className={styles.partTitle}>Why it ranks here</h4>
          <ScoreFactors factors={finding.factors} missing={finding.missing} score={finding.score} layout="rows" />
        </section>
        <section className={styles.part}>
          <h4 className={styles.partTitle}>Measured</h4>
          <Measures measures={finding.measures} limit={6} />
          {finding.candidate ? (
            <p className={styles.partNote}>
              <NoteLink repo={repo} id={finding.candidate.id}>
                Measurement note
              </NoteLink>
            </p>
          ) : null}
        </section>
        <section className={styles.part}>
          <h4 className={styles.partTitle}>What the model says</h4>
          <JudgmentView repo={repo} finding={finding} notes={notes} />
        </section>
      </div>
    </article>
  );
}

// ---------------------------------------------------------------------------
// CTO: trend and module lights
// ---------------------------------------------------------------------------

interface TrendPoint {
  label: string;
  date: string;
  value: number;
  /** True for a key snapshot, false for a quarter start that carries metrics only. */
  key: boolean;
}

interface TrendRow {
  key: string;
  label: string;
  /** The metric name, shown below the label when the label is a readable name. */
  metric: string;
  before: unknown;
  after: unknown;
  delta: number | null;
  /** Relative change after dividing by the size of the repo, for example 0.051. null: the briefing gives none. */
  change: number | null;
  /** The size metric both values were divided by before they were compared, for example "repo.files". */
  relativeTo: string;
  direction: string;
  /** The value at every snapshot up to this one, oldest first. */
  series: TrendPoint[];
  notes: string[];
}

/** Readable names of the repo metrics the briefing follows. */
const METRIC_LABEL: Record<string, string> = {
  "repo.cross_module_refs": "References between modules",
  "repo.cycle_count": "Module cycles",
  "repo.module_edges": "Dependencies between modules",
};

/** What a size metric counts, for "per file". */
const SIZE_UNIT: Record<string, string> = { "repo.files": "file", "repo.modules": "module", "repo.loc": "line" };

function trendRow(raw: Record<string, unknown>, key: string): TrendRow {
  const before = raw.before ?? raw.from ?? raw.t0;
  const after = raw.after ?? raw.to ?? raw.head ?? raw.value;
  const delta = typeof raw.delta === "number" ? raw.delta : typeof before === "number" && typeof after === "number" ? Number((after - before).toFixed(4)) : null;
  const metric = text(raw.metric) || (key.includes(".") ? key : "");
  const named = text(raw.label) || text(raw.title) || METRIC_LABEL[metric] || "";
  return {
    key,
    label: named || metric || text(raw.name) || text(raw.dimension) || key,
    metric: named ? metric : "",
    before,
    after,
    delta,
    change: typeof raw.change === "number" ? raw.change : null,
    relativeTo: text(raw.relative_to),
    // briefing.persona writes "verdict": better | worse | steady
    direction: text(raw.verdict) || text(raw.direction),
    series: (Array.isArray(raw.series) ? raw.series : [])
      .filter(isRecord)
      .filter((point): point is Record<string, unknown> & { value: number } => typeof point.value === "number")
      .map((point) => ({ label: text(point.label), date: text(point.date), value: point.value, key: point.key !== false })),
    notes: Array.isArray(raw.notes) ? raw.notes.filter((item): item is string => typeof item === "string") : [],
  };
}

/**
 * Rows of payload.trend. briefing.persona writes one object per metric: {series, against, before, after,
 * relative_to, change, verdict}, and only "series" at the first key snapshot. A list under "metrics" is read too.
 */
function trendRows(trend: Record<string, unknown>): TrendRow[] {
  for (const field of ["metrics", "items", "dimensions", "rows"]) {
    const list = trend[field];
    if (Array.isArray(list)) return list.filter(isRecord).map((raw, index) => trendRow(raw, String(index)));
  }
  return Object.entries(trend)
    .filter((entry): entry is [string, Record<string, unknown>] => isRecord(entry[1]) && ("series" in entry[1] || "before" in entry[1] || "after" in entry[1]))
    .map(([key, raw]) => trendRow(raw, key));
}

const SPARK_WIDTH = 240;
const SPARK_HEIGHT = 30;

/** The value of one metric at every snapshot, as a small line. Key snapshots get a dot, the last one a filled dot. */
function Sparkline({ points }: { points: TrendPoint[] }) {
  if (points.length < 2) return <span className="faint">one snapshot</span>;
  const values = points.map((point) => point.value);
  const low = Math.min(...values);
  const high = Math.max(...values);
  const pad = 4;
  const x = (index: number) => pad + (index * (SPARK_WIDTH - 2 * pad)) / (points.length - 1);
  // A flat series is drawn as a line through the middle.
  const y = (value: number) => (high === low ? SPARK_HEIGHT / 2 : SPARK_HEIGHT - pad - ((value - low) * (SPARK_HEIGHT - 2 * pad)) / (high - low));
  const first = points[0]!;
  const last = points.at(-1)!;
  const title = `${formatMeasure(first.value)} at ${first.label} (${formatDate(first.date)}) to ${formatMeasure(last.value)} at ${last.label} (${formatDate(last.date)}), ${points.length} snapshots, lowest ${formatMeasure(low)}, highest ${formatMeasure(high)}`;
  return (
    <svg className={styles.spark} width={SPARK_WIDTH} height={SPARK_HEIGHT} viewBox={`0 0 ${SPARK_WIDTH} ${SPARK_HEIGHT}`} role="img" aria-label={title}>
      <title>{title}</title>
      <polyline points={points.map((point, index) => `${x(index).toFixed(1)},${y(point.value).toFixed(1)}`).join(" ")} />
      {points.map((point, index) =>
        point.key || index === points.length - 1 ? (
          <circle key={`${point.label}:${index}`} cx={x(index).toFixed(1)} cy={y(point.value).toFixed(1)} r={index === points.length - 1 ? 3 : 2.2} className={index === points.length - 1 ? styles.sparkLast : undefined} />
        ) : null,
      )}
    </svg>
  );
}

/** "+5.1%" for 0.051. A change that rounds to zero shows as "0%". */
function formatChange(change: number): string {
  const percent = Number((change * 100).toFixed(1));
  return `${percent > 0 ? "+" : ""}${percent}%`;
}

/** Metrics where a higher value is worse or better. Every other metric has no direction. */
const HIGHER_IS: Record<string, "worse" | "better"> = {
  "repo.cycle_count": "worse",
  "repo.file_cycle_count": "worse",
  "repo.resolution_rate": "better",
};

/** The same rows from the metric.value notes of two snapshots, when the briefing carries no trend. */
async function trendFromMetrics(repo: string, manifest: Manifest | null, snapshot: Snapshot | null): Promise<{ rows: TrendRow[]; from: string } | null> {
  const before = previousSnapshot(manifest, snapshot);
  if (!snapshot || !before) return null;
  const metrics = (await getNotes(repo, "metric.value")).filter((note) => note.payload.scope === "repo");
  const pick = (frame: string) => new Map(metrics.filter((note) => note.frame === frame).map((note) => [text(note.payload.metric), note]));
  const old = pick(before.frame);
  const now = pick(snapshot.frame);
  const rows: TrendRow[] = [];
  for (const [name, note] of [...now.entries()].sort(([a], [b]) => a.localeCompare(b))) {
    const earlier = old.get(name);
    const a = earlier?.payload.value;
    const b = note.payload.value;
    if (!earlier || typeof a !== "number" || typeof b !== "number") continue;
    const delta = Number((b - a).toFixed(4));
    const higher = HIGHER_IS[name];
    const direction = delta === 0 || !higher ? "neutral" : delta > 0 === (higher === "worse") ? "worse" : "better";
    rows.push({ key: name, label: METRIC_LABEL[name] ?? name, metric: METRIC_LABEL[name] ? name : "", before: a, after: b, delta, change: null, relativeTo: "", direction, series: [], notes: [earlier.id, note.id] });
  }
  return rows.length > 0 ? { rows, from: before.label } : null;
}

const DIRECTION_TONE: Record<string, BadgeTone> = { worse: "red", better: "green", steady: "muted", neutral: "muted" };
const LIGHT_ORDER: Record<string, number> = { red: 0, amber: 1, green: 2 };

async function Trend({ repo, note, manifest, snapshot }: { repo: string; note: Note; manifest: Manifest | null; snapshot: Snapshot | null }) {
  const trend = isRecord(note.payload.trend) ? note.payload.trend : {};
  let rows = trendRows(trend);
  // The snapshot the values are compared with: "against" of a metric, the label of the previous key snapshot.
  let from = text(trend.from) || text(Object.values(trend).filter(isRecord).find((entry) => text(entry.against))?.against);
  let to = text(trend.to) || (snapshot?.label ?? "");
  if (manifest && snapshot) {
    const index = manifest.all_snapshots.findIndex((entry) => entry.frame === snapshot.frame);
    if (index >= 0) {
      const later = new Set(manifest.all_snapshots.slice(index + 1).map((entry) => entry.label));
      rows = rows.map((row) => ({ ...row, series: row.series.filter((point) => !later.has(point.label)) }));
    }
  }
  // briefing.persona follows three metrics that count couplings and cycles: for each of them lower is better.
  // It writes them with a series. Rows in another form make no such promise.
  let source = rows.some((row) => row.series.length > 0) ? "lower is better, from the briefing note" : "from the briefing note";
  if (rows.length === 0) {
    const computed = await trendFromMetrics(repo, manifest, snapshot);
    if (computed) {
      rows = computed.rows;
      from = computed.from;
      to = snapshot?.label ?? "";
      source = "computed from the metric notes of both snapshots";
    }
  }
  const overall = text(trend.direction);
  const hasSeries = rows.some((row) => row.series.length > 1);
  const compared = rows.some((row) => row.before !== undefined && row.before !== null);
  const span = hasSeries ? `${rows.reduce((most, row) => Math.max(most, row.series.length), 0)} snapshots since ${formatDate(rows.find((row) => row.series.length > 0)?.series[0]?.date)}` : "";

  const columns: Column<TrendRow>[] = [
    {
      id: "label",
      header: "Measure",
      cell: (row) => (
        <span className={styles.trendName}>
          {row.label}
          {row.metric ? <span className={styles.trendMetric}>{row.metric}</span> : null}
        </span>
      ),
    },
    ...(hasSeries ? [{ id: "series", header: "Over time", nowrap: true, cell: (row: TrendRow) => <Sparkline points={row.series} /> }] : []),
    ...(compared
      ? [
          {
            id: "before",
            header: from || "Before",
            numeric: true,
            cell: (row: TrendRow) => (row.notes[0] ? <NoteLink repo={repo} id={row.notes[0]}>{formatMeasure(row.before)}</NoteLink> : formatMeasure(row.before)),
          },
        ]
      : []),
    {
      id: "after",
      header: to || "After",
      numeric: true,
      cell: (row) => {
        const value = row.after ?? row.series.find((point) => point.label === to)?.value;
        return row.notes[1] ? <NoteLink repo={repo} id={row.notes[1]}>{formatMeasure(value)}</NoteLink> : formatMeasure(value);
      },
    },
    ...(compared
      ? [
          {
            id: "delta",
            header: "Change",
            numeric: true,
            cell: (row: TrendRow) =>
              row.change !== null ? (
                <span className={styles.trendChange} title={row.relativeTo ? `Both values were divided by ${row.relativeTo} first, so plain growth of the repository is not read as decline.` : undefined}>
                  {formatChange(row.change)}
                  {row.relativeTo ? <span className={styles.trendMetric}>per {SIZE_UNIT[row.relativeTo] ?? row.relativeTo}</span> : null}
                </span>
              ) : row.delta === null ? (
                <span className="faint">none</span>
              ) : (
                `${row.delta > 0 ? "+" : ""}${formatMeasure(row.delta)}`
              ),
          },
          {
            id: "direction",
            header: "Reading",
            nowrap: true,
            cell: (row: TrendRow) => (row.direction ? <ToneBadge tone={DIRECTION_TONE[row.direction] ?? "muted"}>{row.direction}</ToneBadge> : <span className="faint">not set</span>),
          },
        ]
      : []),
  ];

  return (
    <Panel
      title="Trend"
      tag={rows.length > 0 ? [compared && from && to ? `${from} to ${to}` : compared ? "" : "no earlier key snapshot to compare with", span, source].filter(Boolean).join(", ") : undefined}
      actions={overall ? <ToneBadge tone={DIRECTION_TONE[overall] ?? "muted"}>overall {overall}</ToneBadge> : undefined}
      flush
    >
      {rows.length > 0 ? (
        <DataTable columns={columns} rows={rows} rowKey={(row) => row.key} />
      ) : Object.keys(trend).length > 0 ? (
        <div className={styles.padded}>
          <PayloadView repo={repo} value={trend} />
        </div>
      ) : (
        <p className={styles.padded}>No trend: the export holds one snapshot only, or no metric that exists in both.</p>
      )}
    </Panel>
  );
}

function Lights({ repo, note, snapshot }: { repo: string; note: Note; snapshot?: string }) {
  const lights = (Array.isArray(note.payload.module_lights) ? note.payload.module_lights : [])
    .filter(isRecord)
    .map((raw) => ({
      module: text(raw.module),
      light: text(raw.light),
      findings: typeof raw.findings === "number" ? raw.findings : 0,
      inTop: typeof raw.in_top === "number" ? raw.in_top : 0,
      alarms: typeof raw.alarm_findings === "number" ? raw.alarm_findings : 0,
    }))
    .filter((entry) => entry.module.length > 0)
    .sort((a, b) => (LIGHT_ORDER[a.light] ?? 3) - (LIGHT_ORDER[b.light] ?? 3) || b.findings - a.findings || a.module.localeCompare(b.module));
  const count = (light: string) => lights.filter((entry) => entry.light === light).length;

  return (
    <Panel
      title="Modules"
      tag={lights.length > 0 ? `${count("red")} red, ${count("amber")} amber, ${count("green")} green` : undefined}
      actions={
        <AppLink href={mapHref(repo, { snapshot })} className={styles.action}>
          Open the map
        </AppLink>
      }
    >
      {lights.length === 0 ? (
        <p className="muted">The briefing carries no light per module.</p>
      ) : (
        <ul className={styles.lights}>
          {lights.map((entry) => (
            <li key={entry.module}>
              <AppLink
                href={moduleHref(repo, entry.module, snapshot)}
                className={styles.light}
                title={`${entry.module}: ${entry.light || "no light"}, ${entry.findings} ${entry.findings === 1 ? "finding" : "findings"}${
                  entry.inTop > 0 ? `, ${entry.inTop} in the top of the ranking` : ""
                }${entry.alarms > 0 ? `, ${entry.alarms} about rules or module cycles` : ""}`}
              >
                <i className={`${styles.lamp} ${styles[entry.light] ?? ""}`} aria-hidden="true" />
                <span className={styles.lightName}>{entry.module}</span>
                <span className={styles.lightCount}>{entry.findings}</span>
                <span className={styles.srOnly}>
                  {entry.light}, {entry.findings} findings
                </span>
              </AppLink>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

// ---------------------------------------------------------------------------
// Developer: one module
// ---------------------------------------------------------------------------

async function NewUsages({ repo, module, snapshot }: { repo: string; module: string; snapshot: Snapshot | null }) {
  const items = (await getNotes(repo, "drift.item")).filter(
    (note) => note.payload.type === "new_usage" && note.status !== "rejected" && note.status !== "superseded" && (!snapshot || !note.payload.to_commit || note.payload.to_commit === snapshot.commit),
  );
  if (items.length === 0) return null;
  const measure = (note: Note, key: string): unknown => (isRecord(note.payload.measures) ? note.payload.measures[key] : undefined);
  const incoming = items.filter((note) => measure(note, "dst") === module);
  const outgoing = items.filter((note) => measure(note, "src") === module);

  const list = (rows: Note[], other: "src" | "dst", empty: string) =>
    rows.length === 0 ? (
      <p className="muted">{empty}</p>
    ) : (
      <ul className={styles.usages}>
        {rows.map((note) => {
          const name = text(measure(note, other));
          const src = text(measure(note, "src"));
          const dst = text(measure(note, "dst"));
          return (
            <li key={note.id}>
              <AppLink href={moduleHref(repo, name, snapshot?.label)} className={styles.usageModule}>
                {name}
              </AppLink>
              <span className="num muted">{formatMeasure(measure(note, "weight_after"))} references</span>
              <NoteLink repo={repo} id={note.id}>
                {text(note.payload.title) || note.summary}
              </NoteLink>
              <AppLink href={mapHref(repo, { snapshot: snapshot?.label, edge: `${src}->${dst}`, highlight: [src, dst] })}>Show the edge</AppLink>
            </li>
          );
        })}
      </ul>
    );

  return (
    <Panel title="New usages" tag={`of ${module}, compared with the snapshot before`}>
      <div className={styles.usageColumns}>
        <div className={styles.part}>
          <h4 className={styles.partTitle}>Modules that use {module} for the first time</h4>
          {list(incoming, "src", `No module started to use ${module}.`)}
        </div>
        <div className={styles.part}>
          <h4 className={styles.partTitle}>Modules that {module} uses for the first time</h4>
          {list(outgoing, "dst", `${module} started to use no new module.`)}
        </div>
      </div>
    </Panel>
  );
}

// ---------------------------------------------------------------------------
// The page
// ---------------------------------------------------------------------------

interface BriefingProps {
  repo: string;
  persona: Persona;
  /** The briefing note, from getBriefing. */
  note: Note;
  /** Module chosen by the developer, from the search param "module". */
  module?: string;
}

/**
 * The start page of a repo: the precomputed answer to the question of one persona.
 * It opens with what to fix first. The view spec in payload.view is not used here.
 */
export async function Briefing({ repo, persona, note, module }: BriefingProps) {
  const [manifest, index, notes] = await Promise.all([getManifest(repo), getFindingIndex(repo), getNoteIndex(repo)]);
  const snapshot = manifest?.snapshots.find((entry) => entry.frame === note.frame) ?? pickSnapshot(manifest, text(note.payload.snapshot) || undefined);
  const label = snapshot?.label;
  const role = personaInfo(persona);
  const types = thinkerTypes(manifest);
  const payload = note.payload;
  const mood: MascotMood = (MASCOT_MOODS as readonly string[]).includes(text(payload.mood)) ? (payload.mood as MascotMood) : "attentive";

  // payload.fix_first, at most ten. An entry names the ranked note and the candidate.
  const fromBriefing: Entry[] = [];
  for (const raw of (Array.isArray(payload.fix_first) ? payload.fix_first : []).filter(isRecord)) {
    const finding = index.byId.get(text(raw.ranked)) ?? index.byId.get(text(raw.finding));
    if (!finding || fromBriefing.some((entry) => entry.finding === finding)) continue;
    fromBriefing.push({ position: typeof raw.rank === "number" ? raw.rank : fromBriefing.length + 1, finding });
    if (fromBriefing.length >= MAX_FIX_FIRST) break;
  }

  const all = await getFindings(repo, label);
  const graph = persona === "developer" || persona === "newcomer" ? await getModuleGraph(repo, label) : null;
  const moduleNames = graph ? graph.modules.map((entry) => entry.name).sort((a, b) => a.localeCompare(b)) : [...new Set(all.ranked.flatMap((finding) => finding.modules))].sort((a, b) => a.localeCompare(b));
  const chosen = persona === "developer" && module && (moduleNames.includes(module) || all.ranked.some((finding) => finding.modules.includes(module))) ? module : "";
  const inModule = chosen ? all.ranked.filter((finding) => finding.modules.includes(chosen)) : [];
  const entries: Entry[] = chosen ? inModule.slice(0, MAX_FIX_FIRST).map((finding, position) => ({ position: position + 1, finding })) : fromBriefing;

  // payload.passed_over: findings per detector that the briefing left out so one detector does not fill the list.
  // Assumed shape: {detector: count}. A briefing without the field shows no such line.
  const passedOver = chosen
    ? []
    : Object.entries(isRecord(payload.passed_over) ? payload.passed_over : {})
        .filter((entry): entry is [string, number] => typeof entry[1] === "number" && entry[1] > 0)
        .sort(([a, x], [b, y]) => y - x || a.localeCompare(b));
  // The modules the briefing marks in the map of the newcomer, from the ModuleMap block of its view spec.
  const viewBlocks = isRecord(payload.view) && Array.isArray(payload.view.blocks) ? payload.view.blocks.filter(isRecord) : [];
  const marked = viewBlocks.find((block) => block.component === "ModuleMap")?.highlight;
  const highlight = Array.isArray(marked) ? marked.filter((name): name is string => typeof name === "string") : [];

  const first = fromBriefing[0]?.finding;
  const pointed = first ? (first.ranked ?? first.candidate) : null;
  const violations = persona === "architect" ? all.ranked.filter((finding) => finding.detector === "rule_violation") : [];
  const kinds = manifest?.kinds ?? {};

  const fixFirst = (title: string, tag: string | undefined) => (
    <section className={styles.section} aria-label={title}>
      <header className={styles.sectionHead}>
        <h2>{title}</h2>
        {tag ? <span className={styles.sectionTag}>{tag}</span> : null}
        <AppLink href={findingsHref(repo, { module: chosen || undefined })} className={styles.sectionLink}>
          All {chosen ? inModule.length : all.ranked.length} findings
        </AppLink>
      </header>
      {entries.length === 0 ? (
        <p className={styles.nothing}>
          {chosen ? `No ranked finding names the module ${chosen}.` : "The briefing names no finding to fix first."} That is a statement about the detectors that ran, not a
          proof that nothing is wrong.
        </p>
      ) : (
        <div className={styles.cards}>
          {entries.map((entry) => (
            <FixFirstCard key={entry.finding.id} repo={repo} entry={entry} snapshot={label} notes={notes} warning={persona === "newcomer"} />
          ))}
        </div>
      )}
      {entries.length > 0 && passedOver.length > 0 ? (
        <p className={styles.passedOver}>
          and{" "}
          {passedOver.map(([detector, count], position) => (
            <Fragment key={detector}>
              {position > 0 ? ", " : null}
              <AppLink href={findingsHref(repo, { snapshot: label === pickSnapshot(manifest)?.label ? undefined : label, detector })}>
                {count} more {detectorNoun(detector, count)}
              </AppLink>
            </Fragment>
          ))}
          <span className={styles.passedOverWhy}>The briefing limits how many findings of one detector it lists, so one detector does not fill the list.</span>
        </p>
      ) : null}
    </section>
  );

  return (
    <div className="stack">
      <PageHeader
        eyebrow={
          <>
            <span>Briefing</span>
            <span>{role.label}</span>
            {types[note.thinker] === "llm" ? <Chip tone="llm">headline written by an LLM</Chip> : null}
          </>
        }
        title={text(payload.headline) || note.summary}
        meta={
          <>
            <span>{role.question}</span>
            {snapshot ? (
              <span>
                {snapshot.label} {shortCommit(snapshot.commit)} {formatDate(snapshot.date)}
              </span>
            ) : null}
            <NoteLink repo={repo} id={note.id} />
            {note.thinker ? <ThinkerChip thinker={note.thinker} type={types[note.thinker]} /> : null}
          </>
        }
      />

      <section className={styles.checky} aria-label="Checky">
        {pointed && first ? (
          <MascotCallout repo={repo} note={pointed} mood={mood} text={`${persona === "newcomer" ? "Take care here" : "Fix first"}: ${first.title}`} />
        ) : (
          <MascotCallout mood={mood === "alarmed" ? "attentive" : mood} text="This briefing names no finding to fix first." />
        )}
        {text(payload.mood_reason) ? (
          <p className={styles.mood}>
            <span className={styles.moodName}>Checky is {mood}</span>
            {text(payload.mood_reason)}
          </p>
        ) : null}
      </section>

      {persona === "newcomer" ? (
        <div className="grid">
          <Panel title="Module map" tag={highlight.length > 0 ? "the main modules and how they connect, the modules of the hotspots are marked" : "the main modules and how they connect"}>
            <ModuleMap repo={repo} snapshot={label} highlight={highlight} hideTable />
          </Panel>
        </div>
      ) : null}

      {persona === "architect" ? (
        <div className="grid">
          <Panel title="Rule violations" tag={`${violations.length} at ${label ?? "this snapshot"}`} span={8} flush>
            {violations.length === 0 ? (
              <p className={styles.padded}>No rule violation was found. Only rules that the repository states itself are checked.</p>
            ) : (
              <FindingList repo={repo} notes={violations.map((finding) => finding.id)} persona={persona} />
            )}
          </Panel>
          <Panel title="Decisions and drift" span={4}>
            <ul className={styles.links}>
              <li>
                <AppLink href={`/${repo}/adrs`}>Decisions</AppLink>
                <span className="num muted">{(kinds.adr ?? 0) + (kinds.rule ?? 0)} decisions and rules</span>
              </li>
              <li>
                <AppLink href={`/${repo}/drift`}>Drift</AppLink>
                <span className="num muted">{kinds["drift.item"] ?? 0} differences between snapshots</span>
              </li>
              <li>
                <AppLink href={mapHref(repo, { snapshot: label })}>Map</AppLink>
                <span className="num muted">{kinds["code.dependency_graph"] ?? 0} dependency graphs</span>
              </li>
            </ul>
          </Panel>
        </div>
      ) : null}

      {persona === "developer" ? (
        <section className={styles.picker} aria-label="Module">
          <ParamSelect
            param="module"
            label="My module"
            value={chosen}
            allLabel="whole repository"
            options={moduleNames.map((name) => ({ value: name, label: name }))}
          />
          {chosen ? (
            <>
              <span className="muted">
                {inModule.length} ranked {inModule.length === 1 ? "finding" : "findings"} in <b>{chosen}</b>
              </span>
              <AppLink href={moduleHref(repo, chosen, label)}>Open the module</AppLink>
              <AppLink href={mapHref(repo, { snapshot: label, select: chosen })}>Show in the map</AppLink>
            </>
          ) : (
            <span className="muted">Choose a module to see its findings and who started to use it.</span>
          )}
        </section>
      ) : null}

      {persona === "newcomer"
        ? fixFirst("Hotspots", "places that change often and are hard to read, handle with care")
        : fixFirst(chosen ? `Fix first in ${chosen}` : "Fix first", chosen ? "in rank order" : `${entries.length} findings, in the order of the briefing`)}

      {persona === "cto" ? (
        <div className="grid">
          <Trend repo={repo} note={note} manifest={manifest} snapshot={snapshot ?? null} />
          <Lights repo={repo} note={note} snapshot={label} />
        </div>
      ) : null}

      {persona === "developer" && chosen ? (
        <div className="grid">
          <NewUsages repo={repo} module={chosen} snapshot={snapshot ?? null} />
        </div>
      ) : null}
    </div>
  );
}
