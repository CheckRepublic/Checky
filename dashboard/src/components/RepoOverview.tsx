import { getLevelCounts, getManifest, getNotes, listRepos } from "@/lib/board";
import { formatCost, formatDate, formatDateTime, formatInt, headSnapshot, shortCommit, thinkerTypes, totalNotes } from "@/lib/format";
import { personaInfo, type Persona } from "@/lib/persona";
import type { LevelCount, Note, Pair, Snapshot } from "@/lib/types";

import { DataTable, type Column } from "./DataTable";
import { EmptyState } from "./EmptyState";
import { KindChip } from "./KindChip";
import { LevelChip } from "./LevelChip";
import { MascotCallout } from "./MascotCallout";
import { NoteCard } from "./NoteCard";
import { PageHeader } from "./PageHeader";
import { Panel } from "./Panel";
import { NoteLink } from "./NoteLink";
import styles from "./RepoOverview.module.css";
import { Tiles } from "./Tiles";

const TOP_NOTES = 6;

interface ResolutionRow {
  snapshot: Snapshot;
  resolved: number | null;
  heuristic: number | null;
  external: number | null;
  unresolved: number | null;
  rate: number | null;
  note: string | null;
}

function rankOf(note: Note): number {
  const rank = note.payload.rank;
  return typeof rank === "number" ? rank : Number.POSITIVE_INFINITY;
}

/**
 * Start page of a repo until the briefing exists: the facts of the manifest
 * and the highest notes on the board as entry points into the trace.
 * With "embedded" it is a section below the briefing, without its own title, question and top notes.
 */
export async function RepoOverview({ repo, persona, embedded = false }: { repo: string; persona: Persona; embedded?: boolean }) {
  const manifest = await getManifest(repo);
  if (!manifest) {
    const known = (await listRepos()).find((entry) => entry.name === repo);
    return (
      <div className="stack">
        <PageHeader eyebrow="Overview" title={known?.display_name ?? repo} meta={known?.github} />
        <EmptyState title="No data for this repository yet" command="checky run">
          <p>
            The export holds no manifest for <code>{repo}</code>. Run the analysis, then reload this page.
          </p>
        </EmptyState>
      </div>
    );
  }

  const rows = await getLevelCounts(repo);
  const kindCount = Object.values(manifest.kinds).filter((count) => count > 0).length;
  const boardTotal = Object.values(manifest.board_kinds).reduce((sum, count) => sum + count, 0);

  // Entry points: the notes of the highest levels. Files of E0 and E1 are not read here.
  const top: Note[] = [];
  for (const row of rows) {
    if (row.level < 2 || top.length >= TOP_NOTES) continue;
    for (const { kind } of row.kinds) {
      if (top.length >= TOP_NOTES) break;
      const notes = (await getNotes(repo, kind)).filter((note) => note.level === row.level && note.status === "active");
      top.push(...notes.slice(0, TOP_NOTES - top.length));
    }
  }

  // Findings are ranked per snapshot. Checky points at the first finding of the newest one.
  const active = (await getNotes(repo, "finding.ranked")).filter((note) => note.status === "active");
  const headFrame = headSnapshot(manifest)?.frame;
  const atHead = active.filter((note) => note.frame === headFrame);
  const firstFinding = [...(atHead.length > 0 ? atHead : active)].sort((a, b) => rankOf(a) - rankOf(b))[0];
  const pointed = firstFinding ?? top[0] ?? null;

  const types = thinkerTypes(manifest);
  const role = personaInfo(persona);
  const total = totalNotes(manifest);
  const commitUrl = (commit: string) => (manifest.github ? `https://github.com/${manifest.github}/commit/${commit}` : null);

  const levelColumns: Column<LevelCount>[] = [
    { id: "level", header: "Level", nowrap: true, cell: (row) => <LevelChip level={row.level} withName /> },
    {
      id: "notes",
      header: "Notes",
      numeric: true,
      cell: (row) => formatInt(row.total),
      footer: formatInt(rows.reduce((sum, row) => sum + row.total, 0)),
    },
    {
      id: "kinds",
      header: "Kinds",
      cell: (row) =>
        row.kinds.length === 0 ? (
          <span className="faint">none</span>
        ) : (
          <span className={styles.kinds}>
            {row.kinds.map(({ kind, count }) => (
              <span key={kind} className={styles.kind}>
                <KindChip kind={kind} />
                <span className="num faint">{formatInt(count)}</span>
              </span>
            ))}
          </span>
        ),
      footer: `${kindCount} kinds`,
    },
  ];

  const snapshotColumns: Column<Snapshot>[] = [
    { id: "label", header: "Label", nowrap: true, cell: (row) => <b>{row.label}</b> },
    {
      id: "commit",
      header: "Commit",
      nowrap: true,
      cell: (row) => {
        const url = commitUrl(row.commit);
        return url ? (
          <a href={url} target="_blank" rel="noreferrer" className="mono">
            {shortCommit(row.commit)}
          </a>
        ) : (
          <span className="mono">{shortCommit(row.commit)}</span>
        );
      },
    },
    { id: "date", header: "Date", nowrap: true, cell: (row) => <span className="mono">{formatDate(row.date)}</span> },
    { id: "frame", header: "Frame", cell: (row) => <span className="mono muted">{row.frame}</span> },
  ];

  // How well the references between files were resolved, one row per key snapshot. The examples of
  // unresolved references stay in the payload of the graph note, which the row links to.
  const graphNotes = new Map((await getNotes(repo, "code.dependency_graph")).map((note) => [note.frame, note.id]));
  const resolutionRows: ResolutionRow[] = manifest.snapshots.flatMap((snapshot) => {
    const raw = manifest.resolution[snapshot.frame];
    if (typeof raw !== "object" || raw === null) return [];
    const value = raw as Record<string, unknown>;
    const count = (key: string): number | null => (typeof value[key] === "number" ? (value[key] as number) : null);
    return [
      {
        snapshot,
        resolved: count("resolved"),
        heuristic: count("heuristic"),
        external: count("external"),
        unresolved: count("unresolved"),
        rate: count("rate"),
        note: graphNotes.get(snapshot.frame) ?? null,
      },
    ];
  });
  const amount = (value: number | null) => (value === null ? <span className="faint">not set</span> : formatInt(value));
  const resolutionColumns: Column<ResolutionRow>[] = [
    { id: "label", header: "Snapshot", nowrap: true, cell: (row) => <b>{row.snapshot.label}</b> },
    { id: "resolved", header: "Through an import", numeric: true, cell: (row) => amount(row.resolved) },
    { id: "heuristic", header: "By heuristic", numeric: true, cell: (row) => amount(row.heuristic) },
    { id: "unresolved", header: "Unresolved", numeric: true, cell: (row) => amount(row.unresolved) },
    { id: "external", header: "To libraries", numeric: true, cell: (row) => amount(row.external) },
    { id: "rate", header: "Rate", numeric: true, cell: (row) => (row.rate === null ? <span className="faint">not set</span> : `${(row.rate * 100).toFixed(1)}%`) },
    { id: "note", header: "Graph note", cell: (row) => (row.note ? <NoteLink repo={repo} id={row.note} /> : <span className="faint">none</span>) },
  ];

  const pairColumns: Column<Pair>[] = [
    { id: "label", header: "Pair", nowrap: true, cell: (row) => <b>{row.label}</b> },
    {
      id: "range",
      header: "From, to",
      nowrap: true,
      cell: (row) => (
        <span className="mono">
          {shortCommit(row.from)} to {shortCommit(row.to)}
        </span>
      ),
    },
  ];

  return (
    <div className="stack">
      {embedded ? null : (
        <>
          <PageHeader
            eyebrow="Overview"
            title={manifest.display_name}
            meta={
              <>
                {manifest.github ? (
                  <a href={`https://github.com/${manifest.github}`} target="_blank" rel="noreferrer">
                    {manifest.github}
                  </a>
                ) : null}
                {manifest.default_ref ? <span>ref {manifest.default_ref}</span> : null}
                {manifest.generated_at ? <span>exported {formatDateTime(manifest.generated_at)}</span> : null}
              </>
            }
          />

          <section className={styles.ask} aria-label="Question of the persona">
            <p className={styles.question}>
              <span className="eyebrow">{role.label} asks</span>
              {role.question}
            </p>
            {pointed ? (
              <MascotCallout repo={repo} note={pointed} mood={firstFinding ? "attentive" : "calm"} />
            ) : (
              <MascotCallout mood="calm" text="The board holds no finding or insight yet. The facts of the export are below." />
            )}
          </section>
        </>
      )}

      <Tiles
        items={[
          {
            label: "Notes",
            value: formatInt(total),
            hint: boardTotal > total ? `exported, ${formatInt(boardTotal)} on the board` : `${kindCount} kinds`,
          },
          { label: "Findings", value: formatInt(manifest.kinds["finding.ranked"] ?? 0), hint: "ranked" },
          {
            label: "Snapshots",
            value: formatInt(manifest.snapshots.length),
            hint:
              manifest.all_snapshots.length > manifest.snapshots.length
                ? `in full detail, ${manifest.all_snapshots.length - manifest.snapshots.length} more with metrics only`
                : `${manifest.pairs.length} ${manifest.pairs.length === 1 ? "pair" : "pairs"}`,
          },
          { label: "Runs", value: formatInt(manifest.runs.length), hint: `${Object.keys(types).length} thinkers` },
          {
            label: "Model cost",
            value: formatCost(manifest.usage.cost_usd),
            hint: `${formatInt(manifest.usage.input_tokens + manifest.usage.output_tokens)} tokens`,
          },
        ]}
      />

      <div className="grid">
        <Panel title="Notes by level" tag="E4 topic down to E0 observation" span={7} flush>
          <DataTable columns={levelColumns} rows={rows} rowKey={(row) => `E${row.level}`} />
        </Panel>

        <Panel title="Snapshots" tag="states of the code that were analysed" span={5} flush>
          <DataTable columns={snapshotColumns} rows={manifest.snapshots} rowKey={(row) => row.frame || row.label} empty="No snapshot in the manifest." />
          {manifest.pairs.length > 0 ? (
            <div className={styles.pairs}>
              <DataTable columns={pairColumns} rows={manifest.pairs} rowKey={(row) => row.frame || row.label} />
            </div>
          ) : null}
        </Panel>

        {embedded ? null : (
          <Panel title="Top of the board" tag="highest levels first, each note opens its trace">
            {top.length === 0 ? (
              <p className="muted">No note on E2 or above yet.</p>
            ) : (
              <div className={styles.cards}>
                {top.map((note) => (
                  <NoteCard key={note.id} repo={repo} note={note} thinkerType={types[note.thinker]} />
                ))}
              </div>
            )}
          </Panel>
        )}

        {resolutionRows.length > 0 ? (
          <Panel title="Resolution" tag="references between files, rate = (import + heuristic) / (import + heuristic + unresolved)" flush>
            <DataTable columns={resolutionColumns} rows={resolutionRows} rowKey={(row) => row.snapshot.frame} />
          </Panel>
        ) : null}
      </div>
    </div>
  );
}
