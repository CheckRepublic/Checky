import type { Metadata } from "next";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { PageHeader } from "@/components/PageHeader";
import { GraphFocus } from "@/components/views/GraphFocus";
import { SnapshotSwitch } from "@/components/views/SnapshotSwitch";
import { getManifest } from "@/lib/board";
import { formatDate, shortCommit } from "@/lib/format";
import { getModuleGraph } from "@/lib/graph";
import { mapHref, moduleHref } from "@/lib/links";
import { SNAPSHOT_PARAM, firstParam, pickSnapshot } from "@/lib/snapshots";

type Props = PageProps<"/[repo]/map/[module]">;

/**
 * The module name of the address. In Next.js 16.4 the page gets the segment still encoded and
 * generateMetadata gets it decoded, so a name is decoded only when the graph does not know it as given.
 */
function moduleName(segment: string, known: (name: string) => boolean): string {
  if (known(segment)) return segment;
  try {
    return decodeURIComponent(segment);
  } catch {
    return segment;
  }
}

export async function generateMetadata(props: Props): Promise<Metadata> {
  const { repo, module: segment } = await props.params;
  const graph = await getModuleGraph(repo);
  return { title: `Module ${moduleName(segment, (name) => graph?.byName.has(name) ?? false)}` };
}

export default async function ModulePage(props: Props) {
  const [{ repo, module: segment }, search] = await Promise.all([props.params, props.searchParams]);
  const manifest = await getManifest(repo);
  const snapshot = pickSnapshot(manifest, firstParam(search[SNAPSHOT_PARAM]));
  const graph = await getModuleGraph(repo, snapshot?.label);
  const name = moduleName(segment, (candidate) => graph?.byName.has(candidate) ?? false);
  const info = graph?.byName.get(name);

  return (
    <div className="stack">
      <PageHeader
        eyebrow={
          <>
            <AppLink href={mapHref(repo, { snapshot: snapshot?.label })}>Map</AppLink>
            <span>Module</span>
            {info && info.cycle !== -1 ? <Chip tone="out">in a cycle</Chip> : null}
          </>
        }
        title={name}
        meta={
          info ? (
            <>
              {info.group ? <span>group {info.group}</span> : null}
              <span>used by {info.fanIn}</span>
              <span>uses {info.fanOut}</span>
              {snapshot ? (
                <span>
                  {snapshot.label} {shortCommit(snapshot.commit)} {formatDate(snapshot.date)}
                </span>
              ) : null}
            </>
          ) : undefined
        }
      >
        <SnapshotSwitch snapshots={manifest?.snapshots ?? []} current={snapshot?.label} hrefFor={(label) => moduleHref(repo, name, label)} />
      </PageHeader>

      <GraphFocus repo={repo} module={name} snapshot={snapshot?.label} />
    </div>
  );
}
