import type { Metadata } from "next";

import { EmptyState } from "@/components/EmptyState";
import { PageHeader } from "@/components/PageHeader";
import { ModuleMap } from "@/components/views/ModuleMap";
import { SnapshotSwitch } from "@/components/views/SnapshotSwitch";
import { getManifest } from "@/lib/board";
import { formatDate, shortCommit } from "@/lib/format";
import { getModuleGraph } from "@/lib/graph";
import { SNAPSHOT_PARAM, firstParam, pickSnapshot, withParams } from "@/lib/snapshots";

export const metadata: Metadata = { title: "Map" };

export default async function MapPage(props: PageProps<"/[repo]/map">) {
  const [{ repo }, search] = await Promise.all([props.params, props.searchParams]);
  const manifest = await getManifest(repo);
  const snapshot = pickSnapshot(manifest, firstParam(search[SNAPSHOT_PARAM]));
  const graph = await getModuleGraph(repo, snapshot?.label);
  const highlight = (firstParam(search.highlight) ?? "")
    .split(",")
    .map((name) => name.trim())
    .filter((name) => name.length > 0);
  const min = Number(firstParam(search.min));

  // The other snapshot keeps the marked modules, and drops the selection of one edge or module.
  const hrefFor = (label: string) => withParams(`/${repo}/map`, { [SNAPSHOT_PARAM]: label, highlight: highlight.join(",") || undefined });

  return (
    <div className="stack">
      <PageHeader
        eyebrow="Map"
        title="Modules and their dependencies"
        meta={
          graph ? (
            <>
              <span>{graph.modules.length} modules</span>
              <span>{graph.edges.length} edges</span>
              <span>
                {graph.cycles.length} {graph.cycles.length === 1 ? "cycle" : "cycles"}
              </span>
              {snapshot ? (
                <span>
                  {snapshot.label} {shortCommit(snapshot.commit)} {formatDate(snapshot.date)}
                </span>
              ) : null}
            </>
          ) : undefined
        }
      >
        <SnapshotSwitch snapshots={manifest?.snapshots ?? []} current={snapshot?.label} hrefFor={hrefFor} />
      </PageHeader>

      {graph ? (
        <ModuleMap
          repo={repo}
          snapshot={snapshot?.label}
          highlight={highlight}
          syncUrl
          initial={{
            select: firstParam(search.select),
            edge: firstParam(search.edge),
            cycles: firstParam(search.cycles) === "1",
            min: Number.isFinite(min) && min > 0 ? min : undefined,
            group: firstParam(search.group),
            q: firstParam(search.q),
          }}
        />
      ) : (
        <EmptyState title="No dependency graph for this snapshot" command="checky run">
          <p>
            The map draws the note of the kind <code>code.dependency_graph</code>. The export holds none
            {snapshot ? ` for the snapshot ${snapshot.label}` : ""}.
          </p>
        </EmptyState>
      )}
    </div>
  );
}
