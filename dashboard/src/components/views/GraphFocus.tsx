import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { DataTable, type Column } from "@/components/DataTable";
import { NoteLink } from "@/components/NoteLink";
import { Panel } from "@/components/Panel";
import { getManifest, query } from "@/lib/board";
import { getFindings } from "@/lib/findings";
import { formatInt } from "@/lib/format";
import { fileUrl, getModuleFileEdges, getModuleGraph, type FileEdge, type GraphEdge } from "@/lib/graph";
import { mapHref, moduleHref } from "@/lib/links";
import type { Note } from "@/lib/types";

import { FindingList } from "./FindingList";
import styles from "./GraphFocus.module.css";
import { formatMeasure } from "./Measures";

interface GraphFocusProps {
  repo: string;
  /** Name of the module. */
  module: string;
  /** Label of the snapshot. Default: the newest. */
  snapshot?: string;
  /** Frame named by a saved answer. */
  frame?: string;
}

const FILE_EDGES = 30;

const baseName = (path: string): string => path.split("/").at(-1) ?? path;

function Neighbours({
  repo,
  title,
  edges,
  side,
  snapshot,
}: {
  repo: string;
  title: string;
  edges: GraphEdge[];
  side: "src" | "dst";
  snapshot?: string;
}) {
  const max = Math.max(1, ...edges.map((edge) => edge.weight));
  return (
    <div className={styles.column}>
      <h3 className={styles.columnTitle}>
        {title} <span className={styles.count}>{edges.length}</span>
      </h3>
      {edges.length === 0 ? (
        <p className={styles.none}>none</p>
      ) : (
        <ul className={styles.neighbours}>
          {edges.map((edge) => {
            const other = edge[side];
            return (
              <li key={other} className={edge.inCycle ? styles.inCycle : undefined}>
                <AppLink href={moduleHref(repo, other, snapshot)} className={styles.neighbour}>
                  {other}
                </AppLink>
                <span className={styles.track}>
                  <i style={{ width: `${Math.max(2, Math.round((edge.weight / max) * 100))}%` }} />
                </span>
                <AppLink
                  href={mapHref(repo, { snapshot, edge: `${edge.src}->${edge.dst}` })}
                  className={styles.weight}
                  title={`${edge.weight} references from ${edge.src} to ${edge.dst}. Show the edge in the map.`}
                >
                  {formatInt(edge.weight)}
                </AppLink>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

/**
 * One module with its direct neighbours, its file dependencies in and out,
 * its metrics and its findings.
 */
export async function GraphFocus({ repo, module, snapshot, frame }: GraphFocusProps) {
  const [manifest, graph] = await Promise.all([getManifest(repo), getModuleGraph(repo, snapshot, frame)]);
  const info = graph?.byName.get(module);
  if (!graph || !info) {
    return (
      <p className={styles.missing}>
        {graph ? (
          <>
            The dependency graph of {graph.snapshot?.label ?? "this snapshot"} has no module named <code>{module}</code>.{" "}
            <AppLink href={mapHref(repo, { snapshot: graph.snapshot?.label })}>Open the map</AppLink>
          </>
        ) : frame ? "The graph of the recorded snapshot is no longer in the export." : (
          <>The export holds no dependency graph{snapshot ? ` for the snapshot ${snapshot}` : ""}.</>
        )}
      </p>
    );
  }

  const label = graph.snapshot?.label;
  const github = manifest?.github;
  const incoming = graph.edges.filter((edge) => edge.dst === module).sort((a, b) => b.weight - a.weight || a.src.localeCompare(b.src));
  const outgoing = graph.edges.filter((edge) => edge.src === module).sort((a, b) => b.weight - a.weight || a.dst.localeCompare(b.dst));
  const cycleMembers = info.cycle === -1 ? [] : (graph.cycles[info.cycle] ?? []);

  const [fileEdges, findings, metricNotes] = await Promise.all([
    getModuleFileEdges(repo, graph, module, FILE_EDGES),
    getFindings(repo, graph.snapshot),
    query(repo, { kind: "metric.value", where: { subject: `module:${module}` }, frame: graph.note.frame }),
  ]);
  const own = [...findings.ranked, ...findings.unranked, ...findings.notAnalysed].filter((finding) => finding.modules.includes(module));
  const metrics = metricNotes
    .filter((note) => note.status !== "rejected" && note.status !== "superseded")
    .sort((a, b) => String(a.payload.metric).localeCompare(String(b.payload.metric)));

  const fileColumns = (direction: "in" | "out"): Column<FileEdge>[] => [
    {
      id: "from",
      header: direction === "in" ? "File that uses the module" : "File of the module",
      cell: (row) => {
        const url = fileUrl(github, graph.commit, row.srcFile, row.line);
        const text = `${baseName(row.srcFile)}${row.line > 0 ? `:${row.line}` : ""}`;
        return (
          <span className={styles.fileCell} title={row.srcFile}>
            {url ? (
              <a href={url} target="_blank" rel="noreferrer" className={styles.file}>
                {text}
              </a>
            ) : (
              <span className={styles.file}>{text}</span>
            )}
            {direction === "in" ? <span className={styles.fileModule}>{row.srcModule}</span> : null}
          </span>
        );
      },
    },
    {
      id: "to",
      header: direction === "in" ? "File of the module" : "File it uses",
      cell: (row) => {
        const url = fileUrl(github, graph.commit, row.dstFile);
        return (
          <span className={styles.fileCell} title={row.dstFile}>
            {url ? (
              <a href={url} target="_blank" rel="noreferrer" className={styles.file}>
                {baseName(row.dstFile)}
              </a>
            ) : (
              <span className={styles.file}>{baseName(row.dstFile)}</span>
            )}
            {direction === "out" ? <span className={styles.fileModule}>{row.dstModule}</span> : null}
          </span>
        );
      },
    },
    {
      id: "how",
      header: "Found by",
      nowrap: true,
      cell: (row) =>
        row.heuristic ? (
          <span className={`${styles.resolved} ${styles.heuristic}`} title="Found by a heuristic: same package, wildcard import or index file">
            heuristic
          </span>
        ) : (
          <span className={styles.resolved} title="Resolved through an import">
            import
          </span>
        ),
    },
  ];
  // The export holds one row per file pair, so the list has no weight to sort by.
  const fileTag = (total: number): string =>
    total > FILE_EDGES ? `first ${FILE_EDGES} of ${formatInt(total)} file dependencies, in path order` : `${formatInt(total)} file dependencies, in path order`;

  const metricColumns: Column<Note>[] = [
    {
      id: "metric",
      header: "Metric",
      nowrap: true,
      // The name opens the note. A column with the note id did not fit next to the findings.
      cell: (row) => (
        <NoteLink repo={repo} id={row.id} title="Open the metric note with its trace">
          {String(row.payload.metric ?? row.id)}
        </NoteLink>
      ),
    },
    {
      id: "value",
      header: "Value",
      numeric: true,
      cell: (row) => (
        <>
          {formatMeasure(row.payload.value)}
          {typeof row.payload.unit === "string" && row.payload.unit ? <span className={styles.unit}> {row.payload.unit}</span> : null}
        </>
      ),
    },
    {
      id: "details",
      header: "Details",
      cell: (row) => {
        const details = row.payload.details;
        const entries = typeof details === "object" && details !== null ? Object.entries(details as Record<string, unknown>) : [];
        return entries.length === 0 ? (
          <span className="faint">none</span>
        ) : (
          <span className="mono">{entries.map(([key, value]) => `${key} ${formatMeasure(value)}`).join(", ")}</span>
        );
      },
    },
  ];

  return (
    <div className="grid">
      <Panel
        title="Neighbours"
        tag={`direct dependencies at ${label ?? "this snapshot"}`}
        actions={
          <AppLink href={mapHref(repo, { snapshot: label, select: module })} className={styles.action}>
            Show in the map
          </AppLink>
        }
      >
        <div className={styles.bowtie}>
          <Neighbours repo={repo} title="Used by" edges={incoming} side="src" snapshot={label} />
          <div className={styles.centre}>
            <span className={styles.arrow} aria-hidden="true">
              →
            </span>
            <div className={`${styles.self} ${info.cycle === -1 ? "" : styles.selfCycle}`}>
              <span className={styles.selfName}>{info.name}</span>
              <span className={styles.selfMeta}>
                {info.group ? `${info.group}, ` : ""}
                {formatInt(info.files)} files, {formatInt(info.loc)} lines
              </span>
              <span className={styles.selfMeta}>
                {formatInt(info.weightIn)} references in, {formatInt(info.weightOut)} out
              </span>
              {fileEdges.available ? <span className={styles.selfMeta}>{formatInt(fileEdges.internal)} references inside the module</span> : null}
            </div>
            <span className={styles.arrow} aria-hidden="true">
              →
            </span>
          </div>
          <Neighbours repo={repo} title="Uses" edges={outgoing} side="dst" snapshot={label} />
        </div>
        {cycleMembers.length > 0 ? (
          <p className={styles.cycle}>
            <Chip tone="out">cycle</Chip>
            <span>
              This module is part of a cycle of {cycleMembers.length} modules:{" "}
              {cycleMembers.map((name, index) => (
                <span key={name}>
                  {index > 0 ? ", " : ""}
                  {name === module ? (
                    <b>{name}</b>
                  ) : (
                    <AppLink href={moduleHref(repo, name, label)}>{name}</AppLink>
                  )}
                </span>
              ))}
              . Edges inside the cycle are red.
            </span>
          </p>
        ) : null}
        <p className={styles.sourceLine}>
          Source: <NoteLink repo={repo} id={graph.note.id}>{graph.note.summary || graph.note.id}</NoteLink>
        </p>
      </Panel>

      <Panel
        title="File edges in"
        tag={fileEdges.available ? fileTag(fileEdges.incomingTotal) : undefined}
        span={6}
        flush
      >
        {fileEdges.available ? (
          <DataTable
            columns={fileColumns("in")}
            rows={fileEdges.incoming}
            rowKey={(row) => `${row.srcFile}|${row.dstFile}`}
            empty="No file of another module refers to this module."
          />
        ) : (
          <p className={styles.padded}>The export holds no attachment for the dependency graph, so file-level edges cannot be listed.</p>
        )}
      </Panel>

      <Panel
        title="File edges out"
        tag={fileEdges.available ? fileTag(fileEdges.outgoingTotal) : undefined}
        span={6}
        flush
      >
        {fileEdges.available ? (
          <DataTable
            columns={fileColumns("out")}
            rows={fileEdges.outgoing}
            rowKey={(row) => `${row.srcFile}|${row.dstFile}`}
            empty="This module refers to no file of another module."
          />
        ) : (
          <p className={styles.padded}>The export holds no attachment for the dependency graph, so file-level edges cannot be listed.</p>
        )}
      </Panel>

      <Panel title="Metrics" tag="metric.value notes of this module" span={5} flush>
        <DataTable columns={metricColumns} rows={metrics} rowKey={(row) => row.id} empty="The export holds no metric for this module at this snapshot." />
      </Panel>

      <Panel title="Findings" tag={`${own.length} at ${label ?? "this snapshot"}`} span={7} flush>
        {own.length === 0 ? (
          <p className={styles.padded}>No finding names this module. That is a statement about the detectors that ran, not a proof that nothing is wrong.</p>
        ) : (
          <FindingList repo={repo} notes={own.map((finding) => finding.id)} />
        )}
      </Panel>
    </div>
  );
}
