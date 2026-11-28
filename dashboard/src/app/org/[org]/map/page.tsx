import type { Metadata } from "next";
import { Fragment, Suspense, type ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { EmptyState } from "@/components/EmptyState";
import { Fold } from "@/components/Fold";
import { NoteLink } from "@/components/NoteLink";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { OrgMapCanvas, type OrgMapEdge, type OrgMapNode } from "@/components/views/OrgMapCanvas";
import { getNoteIndex } from "@/lib/board";
import { formatInt, githubUrl } from "@/lib/format";
import { orgMapHref } from "@/lib/links";
import { getOrg } from "@/lib/org";
import { neighbours, repoLines } from "@/lib/orgModel";
import { firstParam } from "@/lib/snapshots";
import type { OrgEdge, OrgEdgeSample } from "@/lib/types";

import { NoRollup, linkedRepos, orgRef } from "../shared";

export async function generateMetadata(props: PageProps<"/org/[org]/map">): Promise<Metadata> {
  const { org } = await props.params;
  return { title: `Repository map · ${(await orgRef(org))?.display_name ?? org}` };
}

/** How each kind reads in a sentence, singular and plural. An unknown kind is shown as written. */
const KINDS: Record<string, [string, string]> = {
  java_import: ["Java import", "Java imports"],
  npm_import: ["npm import", "npm imports"],
  maven_dependency: ["Maven dependency", "Maven dependencies"],
  npm_dependency: ["npm dependency", "npm dependencies"],
};

const kindLabel = (kind: string, count = 2) => (KINDS[kind] ? KINDS[kind][count === 1 ? 0 : 1] : kind);

/** Sample references shown before "Show all". */
const SAMPLES_OPEN = 2;

interface EdgeRow extends OrgEdge {
  id: string;
  srcName: string;
  dstName: string;
  srcGithub: string;
  srcLinked: boolean;
  dstLinked: boolean;
  /** Whether the code.boundary notes are in the repos' exports, so their links lead somewhere. */
  consumerKnown: boolean;
  providerKnown: boolean;
}

interface ProviderGroup {
  repo: string;
  name: string;
  linked: boolean;
  consumers: number;
  weight: number;
  rows: EdgeRow[];
}

const MISSING = "rounded-lg border border-dashed border-border-strong px-4 py-3.5 text-sm text-muted-foreground";

function Samples({ row }: { row: EdgeRow }) {
  const item = (sample: OrgEdgeSample) => {
    const url = githubUrl(row.srcGithub || undefined, { commit: row.consumer_commit || null, path: sample.file, start: sample.line || null });
    const place = `${sample.file}${sample.line ? `:${sample.line}` : ""}`;
    return (
      <li key={`${sample.file}:${sample.line}:${sample.name}`} className="flex min-w-0 flex-col">
        {url ? (
          <a href={url} target="_blank" rel="noreferrer" className="font-mono text-xs text-primary [overflow-wrap:anywhere] hover:underline">
            {place}
          </a>
        ) : (
          <span className="font-mono text-xs [overflow-wrap:anywhere]">{place}</span>
        )}
        {sample.name ? <span className="font-mono text-xs text-muted-foreground [overflow-wrap:anywhere]">{sample.name}</span> : null}
      </li>
    );
  };
  if (row.samples.length === 0) return <span className="text-xs text-muted-foreground">No sample reference in the summary.</span>;
  const list = "m-0 flex list-none flex-col gap-0.5 p-0";
  return (
    <>
      <ul className={list}>{row.samples.slice(0, SAMPLES_OPEN).map(item)}</ul>
      {row.samples.length > SAMPLES_OPEN ? (
        <Fold summary={`Show all ${row.samples.length}`} className="text-xs" contentClassName="mt-1">
          <ul className={list}>{row.samples.slice(SAMPLES_OPEN).map(item)}</ul>
        </Fold>
      ) : null}
      {row.weight > row.samples.length ? (
        <span className="text-xs text-faint">
          {row.samples.length} samples of {formatInt(row.weight)} references
        </span>
      ) : null}
    </>
  );
}

export default async function OrgMapPage(props: PageProps<"/org/[org]/map">) {
  const [{ org }, search] = await Promise.all([props.params, props.searchParams]);
  const [rollup, ref, linked] = await Promise.all([getOrg(org), orgRef(org), linkedRepos()]);
  const name = rollup?.display_name ?? ref?.display_name ?? org;
  if (!rollup) return <NoRollup title="Repository map" org={org} name={name} />;

  const repoOf = new Map(rollup.repos.map((repo) => [repo.name, repo]));
  const nodes: OrgMapNode[] = rollup.graph.nodes.map((node) => {
    const repo = repoOf.get(node.repo);
    return {
      repo: node.repo,
      title: repo?.display_name ?? node.repo,
      loc: node.loc || (repo ? repoLines(repo) : 0),
      findings: node.findings,
      linked: linked.has(node.repo),
      failed: repo !== undefined && repo.status !== "ok",
    };
  });
  const inGraph = new Set(nodes.map((node) => node.repo));
  const graphEdges = rollup.graph.edges.filter((edge) => inGraph.has(edge.src) && inGraph.has(edge.dst));
  const wanted = firstParam(search.repo) ?? "";
  const selected = inGraph.has(wanted) ? wanted : null;
  const titleOf = (repo: string) => repoOf.get(repo)?.display_name ?? repo;

  // Each repo's note index once, for the boundary notes of all its edges.
  const noteRepos = [...new Set(graphEdges.flatMap((edge) => [edge.src, edge.dst]))].filter((repo) => linked.has(repo));
  const indexes = new Map(await Promise.all(noteRepos.map(async (repo) => [repo, await getNoteIndex(repo)] as const)));
  const hasNote = (repo: string, id: string) => Boolean(id && indexes.get(repo)?.has(id));

  const allRows: EdgeRow[] = graphEdges.map((edge, index) => ({
    ...edge,
    // By position in the whole list, not by name: repo names may hold "-", so shop-api -> web and
    // shop -> api-web would share an id. A selection filters the rows but keeps their ids.
    id: `link-${index}`,
    srcName: titleOf(edge.src),
    dstName: titleOf(edge.dst),
    srcGithub: repoOf.get(edge.src)?.github ?? "",
    srcLinked: linked.has(edge.src),
    dstLinked: linked.has(edge.dst),
    consumerKnown: hasNote(edge.src, edge.consumer_note),
    providerKnown: hasNote(edge.dst, edge.provider_note),
  }));
  const links: OrgMapEdge[] = allRows.map((row) => ({ id: row.id, src: row.src, dst: row.dst, kind: kindLabel(row.kind, row.weight), weight: row.weight, testOnly: row.test_only }));
  const rows = selected ? allRows.filter((row) => row.src === selected || row.dst === selected) : allRows;

  // One group per repository that is used, the one most others use first.
  const byProvider = new Map<string, EdgeRow[]>();
  for (const row of rows) byProvider.set(row.dst, [...(byProvider.get(row.dst) ?? []), row]);
  const groups: ProviderGroup[] = [...byProvider.entries()]
    .map(([repo, own]) => ({
      repo,
      name: titleOf(repo),
      linked: linked.has(repo),
      consumers: new Set(own.map((row) => row.src)).size,
      weight: own.reduce((sum, row) => sum + row.weight, 0),
      rows: [...own].sort((a, b) => b.weight - a.weight || a.srcName.localeCompare(b.srcName)),
    }))
    .sort((a, b) => b.consumers - a.consumers || b.weight - a.weight || a.name.localeCompare(b.name));

  const repoLink = (repo: string, title: string, isLinked: boolean) =>
    isLinked ? (
      <AppLink href={`/${repo}`} className="font-medium text-primary hover:underline">
        {title}
      </AppLink>
    ) : (
      <span className="font-medium">{title}</span>
    );

  const selectLinks = (repos: readonly string[]): ReactNode =>
    repos.length === 0 ? (
      <span className="text-muted-foreground">none</span>
    ) : (
      repos.map((repo, index) => (
        <Fragment key={repo}>
          {index > 0 ? ", " : null}
          <AppLink href={orgMapHref(org, { repo })} scroll={false} className="text-primary no-underline hover:underline">
            {titleOf(repo)}
          </AppLink>
        </Fragment>
      ))
    );

  const around = selected ? neighbours(graphEdges, selected) : null;
  const selectedRepo = selected ? repoOf.get(selected) : undefined;
  const summary =
    selected && around ? (
      <section aria-label={`Links of ${titleOf(selected)}`} className="flex flex-col gap-2 rounded-lg bg-card px-5 py-4 shadow-card sm:flex-row sm:items-start sm:justify-between sm:gap-6">
        <div className="flex min-w-0 flex-col gap-1 text-sm">
          <h2 className="text-base font-semibold">{titleOf(selected)}</h2>
          <p>
            <span className="text-muted-foreground">Used by: </span>
            {selectLinks(around.usedBy)}
          </p>
          <p>
            <span className="text-muted-foreground">Uses: </span>
            {selectLinks(around.uses)}
          </p>
          {selectedRepo && selectedRepo.status !== "ok" ? (
            <p className="text-xs text-muted-foreground [overflow-wrap:anywhere]">{selectedRepo.error ?? "The summary could not read this repository."}</p>
          ) : null}
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 text-sm">
          {linked.has(selected) ? (
            <AppLink href={`/${selected}`} className="font-medium text-primary no-underline hover:underline">
              Open repository
            </AppLink>
          ) : null}
          <AppLink href={orgMapHref(org)} scroll={false} className="text-primary no-underline hover:underline">
            Show all
          </AppLink>
        </div>
      </section>
    ) : null;

  const unresolved = rollup.graph.ambiguous + rollup.graph.unmatched_declared;

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Repository map"
        description={`The repositories of ${name} as cards, and where one uses another as links. Select a repository to see its links.`}
        meta={
          <>
            <span>{nodes.length === 1 ? "1 repository" : `${nodes.length} repositories`}</span>
            <span>
              {allRows.length} {allRows.length === 1 ? "link" : "links"}
            </span>
            {unresolved > 0 ? (
              <span title="References that matched more than one repository, and declared dependencies that matched none, are not drawn">
                {formatInt(unresolved)} {unresolved === 1 ? "reference" : "references"} could not be tied to a single repository
              </span>
            ) : null}
          </>
        }
      />

      {nodes.length === 0 ? (
        <EmptyState title="No repository in this summary">
          <p>The summary of {name} names no repository, so there is nothing to draw.</p>
        </EmptyState>
      ) : (
        <>
          <Suspense fallback={<p className={MISSING}>Loading the map</p>}>
            <OrgMapCanvas nodes={nodes} edges={links} />
          </Suspense>
          {summary}
          {allRows.length === 0 ? (
            <EmptyState title="No links between these repositories" mood="calm">
              <p>
                No repository of {name} references code of another one or declares a dependency on its package. Each one stands on its own, so the map shows them side by side.
              </p>
            </EmptyState>
          ) : rows.length === 0 ? null : (
            <Panel
              title="Links and their evidence"
              description={
                selected
                  ? `The links of ${titleOf(selected)}, by the repository that is used. Sample references at the commit the consumer was analysed at.`
                  : "By the repository that is used. Sample references at the commit the consumer was analysed at."
              }
              flush
            >
              <div className="overflow-x-auto">
                <Table className="text-[13px]">
                  <TableHeader>
                    <TableRow>
                      <TableHead scope="col" className="pl-5">
                        Link
                      </TableHead>
                      <TableHead scope="col" className="text-right">
                        References
                      </TableHead>
                      <TableHead scope="col">Where</TableHead>
                      <TableHead scope="col" className="pr-5">
                        Details
                      </TableHead>
                    </TableRow>
                  </TableHeader>
                  {groups.map((group) => (
                    <TableBody key={group.repo}>
                      <TableRow className="bg-muted/50 hover:bg-muted/50">
                        <TableHead scope="colgroup" colSpan={4} className="h-auto py-2 pl-5 text-[13px] whitespace-normal">
                          <span className="flex flex-wrap items-baseline gap-x-2">
                            {repoLink(group.repo, group.name, group.linked)}
                            <span className="font-normal text-muted-foreground">
                              Used by {group.consumers} {group.consumers === 1 ? "repository" : "repositories"}
                            </span>
                          </span>
                        </TableHead>
                      </TableRow>
                      {group.rows.map((row) => (
                        <TableRow
                          key={row.id}
                          // The canvas scrolls to this row when its edge is clicked and marks it.
                          id={row.id}
                          tabIndex={-1}
                          className="scroll-mt-28 outline-none target:bg-secondary/60 focus-visible:bg-secondary/40 data-marked:bg-secondary/60 data-marked:shadow-[inset_3px_0_0_var(--primary)]"
                        >
                          <TableCell className="min-w-[10rem] pl-5 align-top whitespace-normal">
                            <span className="flex flex-col gap-1">
                              <span className="flex flex-wrap items-center gap-x-1.5">
                                {repoLink(row.src, row.srcName, row.srcLinked)}
                                <span className="text-muted-foreground">uses</span>
                                {repoLink(row.dst, row.dstName, row.dstLinked)}
                              </span>
                              <span className="flex flex-wrap items-center gap-1.5">
                                <Chip>{kindLabel(row.kind)}</Chip>
                                {row.test_only ? <Chip tone="neutral">tests only</Chip> : null}
                              </span>
                            </span>
                          </TableCell>
                          <TableCell className="text-right align-top tabular-nums whitespace-nowrap">
                            <span className="flex flex-col items-end gap-0.5" title={row.package > 0 ? `${row.exact} name a class or module of the other repository, ${row.package} only its package` : undefined}>
                              <span className="font-semibold">{formatInt(row.weight)}</span>
                              <span className="text-xs text-muted-foreground">
                                in {formatInt(row.files)} {row.files === 1 ? "file" : "files"}
                              </span>
                            </span>
                          </TableCell>
                          {/* File paths break anywhere; without a floor a phone squeezes them to a few characters per line. */}
                          <TableCell className="min-w-[18rem] align-top whitespace-normal">
                            <span className="flex min-w-0 flex-col gap-1">
                              <Samples row={row} />
                              {row.packages.length > 0 ? (
                                <span className="text-xs text-muted-foreground">
                                  {row.packages.length === 1 ? "Package" : "Packages"} <span className="font-mono [overflow-wrap:anywhere]">{row.packages.join(", ")}</span>
                                </span>
                              ) : null}
                            </span>
                          </TableCell>
                          <TableCell className="min-w-[10rem] pr-5 align-top whitespace-normal">
                            <span className="flex flex-col gap-1 text-xs">
                              {row.consumerKnown ? (
                                <NoteLink repo={row.src} id={row.consumer_note} title={`The code.boundary note of ${row.srcName}, with its trace`}>
                                  {row.srcName}&apos;s imports
                                </NoteLink>
                              ) : null}
                              {row.providerKnown ? (
                                <NoteLink repo={row.dst} id={row.provider_note} title={`The code.boundary note of ${row.dstName}, with its trace`}>
                                  {row.dstName}&apos;s packages
                                </NoteLink>
                              ) : null}
                            </span>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  ))}
                </Table>
              </div>
            </Panel>
          )}
        </>
      )}
    </div>
  );
}
