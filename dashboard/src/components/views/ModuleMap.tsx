import { Suspense } from "react";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { DataTable, type Column } from "@/components/DataTable";
import { NoteLink } from "@/components/NoteLink";
import { getManifest } from "@/lib/board";
import { formatInt } from "@/lib/format";
import { getModuleGraph } from "@/lib/graph";
import { findingsHref, moduleHref } from "@/lib/links";

import styles from "./ModuleMap.module.css";
import { ModuleMapCanvas } from "./ModuleMapCanvas";
import { ToneBadge } from "./ToneBadge";
import { moduleFindings, toMapData } from "./mapData";
import type { MapInitial, MapNode } from "./mapTypes";

interface ModuleMapProps {
  repo: string;
  /** Label of the snapshot. Default: the newest. */
  snapshot?: string;
  /** Frame named by a saved answer. */
  frame?: string;
  /** Names of modules to mark. */
  highlight?: string[];
  /** State of the controls, from the search params of a page. */
  initial?: MapInitial;
  /** Keeps the state of the controls in the address. Only for a page that shows one map. */
  syncUrl?: boolean;
  /** Leaves out the table of modules, when the map is one part of a longer page. */
  hideTable?: boolean;
}

const TONE_TITLE = {
  red: "At least one finding of this module is among the first ten",
  warn: "Findings of lower rank",
  muted: "Only findings that were not analysed",
} as const;

/**
 * The module graph of one snapshot: modules as nodes, references between modules as weighted edges.
 * The table below the canvas lists the same modules, so the view also works without the canvas.
 */
export async function ModuleMap({ repo, snapshot, frame, highlight = [], initial, syncUrl = false, hideTable = false }: ModuleMapProps) {
  const [manifest, graph] = await Promise.all([getManifest(repo), getModuleGraph(repo, snapshot, frame)]);
  if (!graph) {
    return (
      <p className={styles.missing}>
        {frame ? "The graph of the recorded snapshot is no longer in the export." : (
          <>The export holds no dependency graph{snapshot ? ` for the snapshot ${snapshot}` : ""}. The map needs a note of the kind <code>code.dependency_graph</code>.</>
        )}
      </p>
    );
  }
  if (graph.modules.length === 0) {
    return (
      <p className={styles.missing}>
        The dependency graph <NoteLink repo={repo} id={graph.note.id} /> names no module.
      </p>
    );
  }

  const label = graph.snapshot?.label;
  const data = toMapData(repo, graph, await moduleFindings(repo, graph.snapshot));
  const resolution = graph.note.payload.resolution;
  const rate = typeof resolution === "object" && resolution !== null ? (resolution as Record<string, unknown>).rate : undefined;

  const columns: Column<MapNode>[] = [
    {
      id: "module",
      header: "Module",
      cell: (row) => (
        <AppLink href={moduleHref(repo, row.id, label)} className={styles.moduleLink}>
          {row.id}
        </AppLink>
      ),
    },
    { id: "group", header: "Group", cell: (row) => (row.group ? row.group : <span className="faint">none</span>) },
    { id: "files", header: "Files", numeric: true, cell: (row) => formatInt(row.files) },
    { id: "loc", header: "Lines", numeric: true, cell: (row) => formatInt(row.loc) },
    { id: "fanIn", header: "Used by", numeric: true, cell: (row) => row.fanIn },
    { id: "fanOut", header: "Uses", numeric: true, cell: (row) => row.fanOut },
    { id: "cycle", header: "Cycle", nowrap: true, cell: (row) => (row.cycle === -1 ? <span className="faint">no</span> : <Chip tone="out">cycle {row.cycle + 1}</Chip>) },
    {
      id: "findings",
      header: "Findings",
      numeric: true,
      cell: (row) =>
        row.findings === 0 ? (
          <span className="faint">0</span>
        ) : (
          <AppLink href={findingsHref(repo, { snapshot: label, module: row.id })} className={styles.findingCount} title={TONE_TITLE[row.tone ?? "muted"]}>
            <ToneBadge tone={row.tone ?? "muted"}>{row.findings}</ToneBadge>
          </AppLink>
        ),
    },
  ];

  return (
    <div className={styles.root}>
      <Suspense fallback={<p className={styles.missing}>Loading the map</p>}>
        <ModuleMapCanvas key={data.graphNote} data={data} highlight={highlight} initial={initial} syncUrl={syncUrl} />
      </Suspense>

      <p className={styles.source}>
        <span>
          Source: <NoteLink repo={repo} id={graph.note.id}>{graph.note.summary || graph.note.id}</NoteLink>
        </span>
        {typeof rate === "number" ? <span>{(rate * 100).toFixed(1)}% of the references inside the repository were resolved</span> : null}
        {manifest?.github && graph.commit ? (
          <a href={`https://github.com/${manifest.github}/tree/${graph.commit}`} target="_blank" rel="noreferrer">
            commit {graph.commit.slice(0, 8)}
          </a>
        ) : null}
      </p>

      {hideTable ? null : (
        <div className={styles.table}>
          <DataTable columns={columns} rows={data.nodes} rowKey={(row) => row.id} caption={`Modules of ${label ?? "this snapshot"}, sorted by group and name`} />
        </div>
      )}
    </div>
  );
}
