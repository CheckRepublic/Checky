import type { Metadata } from "next";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { PageStack } from "@/components/PageGrid";
import { PageHeader } from "@/components/PageHeader";
import { Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from "@/components/ui/breadcrumb";
import { GraphFocus } from "@/components/views/GraphFocus";
import { SnapshotSwitch } from "@/components/views/SnapshotSwitch";
import { getManifest } from "@/lib/board";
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
    <PageStack>
      <PageHeader
        breadcrumb={
          <Breadcrumb>
            <BreadcrumbList>
              <BreadcrumbItem>
                <BreadcrumbLink asChild>
                  <AppLink href={mapHref(repo, { snapshot: snapshot?.label })} className="text-primary">
                    Map
                  </AppLink>
                </BreadcrumbLink>
              </BreadcrumbItem>
              <BreadcrumbSeparator />
              <BreadcrumbItem>
                <BreadcrumbPage>Module</BreadcrumbPage>
              </BreadcrumbItem>
            </BreadcrumbList>
          </Breadcrumb>
        }
        eyebrow={info && info.cycle !== -1 ? <Chip tone="danger">in a cycle</Chip> : undefined}
        title={<span className="font-mono">{name}</span>}
        meta={
          info ? (
            <>
              {info.group ? <span>group {info.group}</span> : null}
              <span>used by {info.fanIn}</span>
              <span>uses {info.fanOut}</span>
            </>
          ) : undefined
        }
        actions={<SnapshotSwitch snapshots={manifest?.snapshots ?? []} current={snapshot?.label} hrefFor={(label) => moduleHref(repo, name, label)} />}
      />

      <GraphFocus repo={repo} module={name} snapshot={snapshot?.label} />
    </PageStack>
  );
}
