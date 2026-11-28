import type { Metadata } from "next";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { CodeExcerpt } from "@/components/CodeExcerpt";
import { DataTable, type Column } from "@/components/DataTable";
import { JsonView } from "@/components/JsonView";
import { KindChip } from "@/components/KindChip";
import { LevelChip } from "@/components/LevelChip";
import { NoteLink } from "@/components/NoteLink";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { PayloadView } from "@/components/PayloadView";
import { ThinkerChip } from "@/components/ThinkerChip";
import { TraceChain } from "@/components/TraceChain";
import { getAttachment, getManifest, getNote, getNoteIndex, getRelations, traceChain, traceDependents } from "@/lib/board";
import { formatConfidence, formatDateTime, formatInt, githubUrl, lineRange, shortCommit, thinkerTypes } from "@/lib/format";
import { RELATION_LABEL } from "@/lib/levels";
import { mapHref, moduleHref } from "@/lib/links";
import type { Note, Relation } from "@/lib/types";

import styles from "./page.module.css";

type Props = PageProps<"/[repo]/notes/[id]">;

export async function generateMetadata(props: Props): Promise<Metadata> {
  const { repo, id } = await props.params;
  const note = await getNote(repo, id);
  return { title: note ? `${note.kind} ${note.id}` : "Note" };
}

interface OtherRelation {
  relation: Relation;
  direction: "out" | "in";
  otherId: string;
  other: Note | null;
}

/** Rows of a module graph shown on the page of its note. The map shows all of them. */
const GRAPH_ROWS = 15;

interface EdgeRow {
  src: string;
  dst: string;
  weight: number;
}

interface ModuleRow {
  name: string;
  group: string;
  files: number;
  loc: number;
}

const STATUS_TONE = { proposed: "neutral", active: "neutral", stale: "neutral", superseded: "neutral", rejected: "out" } as const;

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className={styles.fact}>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/** What is inside an attachment, without drawing all of it. */
function describe(value: unknown): string {
  if (Array.isArray(value)) return `list of ${value.length.toLocaleString("en-US")}`;
  if (value === null) return "null";
  if (typeof value === "object") return `object with ${Object.keys(value).length.toLocaleString("en-US")} fields`;
  return typeof value;
}

export default async function NotePage(props: Props) {
  const { repo, id } = await props.params;
  const [manifest, note] = await Promise.all([getManifest(repo), getNote(repo, id)]);
  if (!note) notFound();

  const [sources, dependents, relations, index, attachment] = await Promise.all([
    traceChain(repo, id),
    traceDependents(repo, id),
    getRelations(repo),
    getNoteIndex(repo),
    note.has_attachment ? getAttachment(repo, id) : Promise.resolve(null),
  ]);

  const types = thinkerTypes(manifest);
  const github = manifest?.github;
  const sourceUrl = githubUrl(github, note.locator);
  const payload = note.payload;

  const others: OtherRelation[] = [
    ...relations
      .outgoing(id)
      .filter((relation) => relation.type !== "derived_from" && relation.type !== "evidence")
      .map((relation) => ({ relation, direction: "out" as const, otherId: relation.to, other: index.get(relation.to) ?? null })),
    ...relations
      .incoming(id)
      .filter((relation) => relation.type !== "derived_from" && relation.type !== "evidence")
      .map((relation) => ({ relation, direction: "in" as const, otherId: relation.from, other: index.get(relation.from) ?? null })),
  ];

  const otherColumns: Column<OtherRelation>[] = [
    {
      id: "type",
      header: "This note",
      nowrap: true,
      cell: (row) => <Chip>{RELATION_LABEL[row.relation.type]?.[row.direction] ?? row.relation.type}</Chip>,
    },
    {
      id: "note",
      header: "Note",
      cell: (row) =>
        row.other ? (
          <span className={styles.other}>
            <span className="row">
              <LevelChip level={row.other.level} />
              <KindChip kind={row.other.kind} />
            </span>
            <NoteLink repo={repo} id={row.otherId}>
              {row.other.summary || row.otherId}
            </NoteLink>
          </span>
        ) : (
          <span className="muted">
            <code>{row.otherId}</code> is not in the export
          </span>
        ),
    },
    {
      id: "selector",
      header: "Selector",
      cell: (row) => (row.relation.selector ? <code>{row.relation.selector}</code> : <span className="faint">none</span>),
    },
    {
      id: "confidence",
      header: "Confidence",
      numeric: true,
      cell: (row) => (row.relation.confidence === null ? <span className="faint">not set</span> : row.relation.confidence.toFixed(2)),
    },
  ];

  // The frame of the note in words: the label of its snapshot or pair, and whether that frame is exported in full.
  const frame = [...(manifest?.all_snapshots ?? []), ...(manifest?.all_pairs ?? [])].find((entry) => entry.frame === note.frame);
  const frameIsSnapshot = manifest?.snapshots.some((entry) => entry.frame === note.frame) ?? false;

  // A module graph is drawn by the map. Here its two long lists are shown as short tables, largest first.
  const isGraph = note.kind === "code.dependency_graph" && !note.payload_omitted;
  const record = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);
  const graphModules: ModuleRow[] = isGraph
    ? (Array.isArray(payload.modules) ? payload.modules : [])
        .filter(record)
        .map((raw) => ({
          name: typeof raw.name === "string" ? raw.name : "",
          group: typeof raw.group === "string" ? raw.group : "",
          files: typeof raw.files === "number" ? raw.files : 0,
          loc: typeof raw.loc === "number" ? raw.loc : 0,
        }))
        .sort((a, b) => b.loc - a.loc || a.name.localeCompare(b.name))
    : [];
  const graphEdges: EdgeRow[] = isGraph
    ? (Array.isArray(payload.module_edges) ? payload.module_edges : [])
        .filter(record)
        .map((raw) => ({
          src: typeof raw.src === "string" ? raw.src : "",
          dst: typeof raw.dst === "string" ? raw.dst : "",
          weight: typeof raw.weight === "number" ? raw.weight : 0,
        }))
        .sort((a, b) => b.weight - a.weight || a.src.localeCompare(b.src) || a.dst.localeCompare(b.dst))
    : [];
  // A replaced graph has no map: the map of its snapshot draws the current graph, with other files behind an edge.
  const mapSnapshot = frameIsSnapshot && note.current ? frame?.label : undefined;
  const moduleColumns: Column<ModuleRow>[] = [
    {
      id: "name",
      header: "Module",
      cell: (row) =>
        mapSnapshot ? (
          <AppLink href={moduleHref(repo, row.name, mapSnapshot)} className="mono">
            {row.name}
          </AppLink>
        ) : (
          <span className="mono">{row.name}</span>
        ),
    },
    { id: "group", header: "Group", cell: (row) => row.group || <span className="faint">none</span> },
    { id: "files", header: "Files", numeric: true, cell: (row) => formatInt(row.files) },
    { id: "loc", header: "Lines", numeric: true, cell: (row) => formatInt(row.loc) },
  ];
  const edgeColumns: Column<EdgeRow>[] = [
    {
      id: "edge",
      header: "Edge",
      cell: (row) =>
        mapSnapshot ? (
          <AppLink href={mapHref(repo, { snapshot: mapSnapshot, edge: `${row.src}->${row.dst}`, highlight: [row.src, row.dst] })} className="mono">
            {row.src} → {row.dst}
          </AppLink>
        ) : (
          <span className="mono">
            {row.src} → {row.dst}
          </span>
        ),
    },
    { id: "weight", header: "References", numeric: true, cell: (row) => formatInt(row.weight) },
  ];

  const isCode = note.kind === "code.span" && typeof payload.text === "string";
  const codePath = typeof payload.path === "string" ? payload.path : (note.locator?.path ?? "");
  const codeStart = typeof payload.start === "number" ? payload.start : (note.locator?.start ?? 1);

  return (
    <div className="stack">
      <PageHeader
        eyebrow={
          <>
            <LevelChip level={note.level} withName />
            <KindChip kind={note.kind} />
            <Chip tone={STATUS_TONE[note.status] ?? "neutral"}>{note.status}</Chip>
            {note.current ? null : <Chip tone="out">replaced</Chip>}
            {note.payload_omitted ? <Chip>envelope only</Chip> : null}
          </>
        }
        title={note.summary || "(no summary)"}
        meta={
          <>
            <span>{note.id}</span>
            {note.subject.map((subject) => (
              <span key={`${subject.type}:${subject.ref}`}>
                <span className="faint">{subject.type}:</span>
                {subject.ref}
              </span>
            ))}
          </>
        }
      />

      {note.current ? null : (
        <p className={styles.banner}>
          A later run of {note.thinker || "its thinker"} replaced this note. No view lists it any more. The export keeps it because a note that is shown still points to
          it, so its trace can be followed.
        </p>
      )}
      {note.payload_omitted ? (
        <p className={styles.banner}>
          This note belongs to {frame ? `the snapshot ${frame.label}` : "a snapshot"} that is exported with its metrics only. The export holds its summary, its subject and
          its relations, so a trace can pass through it. Its payload and its attachment are on the board, not in the export.
        </p>
      ) : null}

      <div className="grid">
        {isCode ? (
          <Panel title="Code" tag="the lines this observation points at">
            <CodeExcerpt
              path={codePath}
              start={codeStart}
              end={typeof payload.end === "number" ? payload.end : note.locator?.end}
              text={payload.text as string}
              language={typeof payload.language === "string" ? payload.language : null}
              commit={typeof payload.commit === "string" ? payload.commit : note.locator?.commit}
              url={(typeof payload.url === "string" && payload.url) || sourceUrl}
            />
          </Panel>
        ) : null}

        <Panel title="Payload" tag={note.payload_omitted ? "not in the export" : `fields of ${note.kind}`} span={8}>
          {isGraph ? (
            <div className={styles.graph}>
              <p className="muted">
                {formatInt(graphModules.length)} modules and {formatInt(graphEdges.length)} edges between them.{" "}
                {mapSnapshot ? <AppLink href={mapHref(repo, { snapshot: mapSnapshot })}>Open the map of {mapSnapshot}</AppLink> : null}
              </p>
              <div className={styles.graphTables}>
                <div>
                  <h3 className={styles.subTitle}>Largest modules, {Math.min(GRAPH_ROWS, graphModules.length)} of {formatInt(graphModules.length)}</h3>
                  <DataTable columns={moduleColumns} rows={graphModules.slice(0, GRAPH_ROWS)} rowKey={(row) => row.name} empty="The graph names no module." />
                </div>
                <div>
                  <h3 className={styles.subTitle}>Heaviest edges, {Math.min(GRAPH_ROWS, graphEdges.length)} of {formatInt(graphEdges.length)}</h3>
                  <DataTable columns={edgeColumns} rows={graphEdges.slice(0, GRAPH_ROWS)} rowKey={(row) => `${row.src}->${row.dst}`} empty="The graph has no edge between modules." />
                </div>
              </div>
            </div>
          ) : null}
          {note.payload_omitted ? (
            <p className="muted">The export holds no payload for this note.</p>
          ) : (
            <PayloadView repo={repo} value={payload} skip={isCode ? ["text"] : isGraph ? ["modules", "module_edges"] : undefined} notes={index} />
          )}
          <details className={styles.raw}>
            <summary>Raw JSON of the note</summary>
            <JsonView value={note} />
          </details>
        </Panel>

        <Panel title="Facts" span={4}>
          <dl className={styles.facts}>
            <Fact label="Written by">
              {note.thinker ? <ThinkerChip thinker={note.thinker} type={types[note.thinker]} /> : <span className="faint">unknown</span>}
            </Fact>
            <Fact label="Status">{note.status}</Fact>
            <Fact label="Confidence">
              <span className="num">{formatConfidence(note.confidence)}</span>
            </Fact>
            <Fact label="Time model">{note.time_model}</Fact>
            <Fact label="Valid from">
              <span className="num">{formatDateTime(note.valid_from) || "not set"}</span>
            </Fact>
            <Fact label="Valid to">
              <span className="num">{note.valid_to ? formatDateTime(note.valid_to) : "open"}</span>
            </Fact>
            <Fact label="Recorded">
              <span className="num">{formatDateTime(note.recorded_at) || "not set"}</span>
            </Fact>
            <Fact label="Frame">
              <span className={styles.locator}>
                <span>
                  {frame ? <b>{frame.label} </b> : null}
                  <span className="mono muted">{note.frame || "not set"}</span>
                </span>
                {frame && frame.key === false ? <span className="muted">exported with metrics only</span> : null}
              </span>
            </Fact>
            {note.finding_key ? (
              <Fact label="Finding key">
                <span className="mono">{note.finding_key}</span>
              </Fact>
            ) : null}
            {note.omitted_sources ? (
              <Fact label="Not exported">
                {Object.entries(note.omitted_sources).map(([kind, count]) => (
                  <span key={kind} className={styles.omitted}>
                    <span className="num">{count.toLocaleString("en-US")}</span> sources of kind <code>{kind}</code>
                  </span>
                ))}
              </Fact>
            ) : null}
            <Fact label="Schema">
              <span className="mono">
                {note.kind} v{note.schema_version}
              </span>
            </Fact>
            {note.locator ? (
              <Fact label="Source">
                <span className={styles.locator}>
                  {note.locator.path ? (
                    <span className="mono">
                      {note.locator.path}
                      {note.locator.start != null ? ` ${lineRange(note.locator.start, note.locator.end)}` : ""}
                    </span>
                  ) : null}
                  {note.locator.commit ? <span className="mono muted">commit {shortCommit(note.locator.commit)}</span> : null}
                  {sourceUrl ? (
                    <a href={sourceUrl} target="_blank" rel="noreferrer">
                      Open on GitHub
                    </a>
                  ) : null}
                </span>
              </Fact>
            ) : null}
          </dl>
        </Panel>

        <Panel title="Trace" tag="derived_from and evidence, level by level down to E0">
          <TraceChain repo={repo} note={note} sources={sources} dependents={dependents} thinkerTypes={types} github={github} hideRootCode={isCode} />
        </Panel>

        {others.length > 0 ? (
          <Panel title="Other relations" tag="not part of the trace" flush>
            <DataTable columns={otherColumns} rows={others} rowKey={(row, i) => `${row.direction}:${row.relation.type}:${row.otherId}:${i}`} />
          </Panel>
        ) : null}

        {note.has_attachment ? (
          <Panel title="Attachment" tag="large structure stored next to the note">
            {attachment === null ? (
              <p className="muted">
                This note has an attachment on the board. The export does not include it: there is no file{" "}
                <code>attachments/{note.id}.json</code>.
              </p>
            ) : (
              <>
                {typeof attachment === "object" && !Array.isArray(attachment) ? (
                  <dl className={styles.facts}>
                    {Object.entries(attachment as Record<string, unknown>).map(([key, value]) => (
                      <Fact key={key} label={key}>
                        {typeof value === "object" && value !== null ? describe(value) : <span className="mono">{String(value)}</span>}
                      </Fact>
                    ))}
                  </dl>
                ) : (
                  <p className="muted">The attachment is a {describe(attachment)}.</p>
                )}
                <details className={styles.raw}>
                  <summary>Raw JSON of the attachment, first lines</summary>
                  <JsonView value={attachment} maxLines={120} />
                </details>
              </>
            )}
          </Panel>
        ) : null}
      </div>
    </div>
  );
}
