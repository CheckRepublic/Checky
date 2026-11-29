import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { DataTable, type Column } from "@/components/DataTable";
import { ModuleList } from "@/components/DriftMarks";
import { HashTabs, type HashTab } from "@/components/HashTabs";
import { NoteLink } from "@/components/NoteLink";
import { ToneBadge } from "@/components/views/ToneBadge";
import { driftCounts, driftItems, shownCount, type DriftItem, type PairInfo } from "@/lib/drift";
import { formatInt, githubUrl } from "@/lib/format";
import { num, str } from "@/lib/payload";
import type { Manifest } from "@/lib/types";

import { show } from "./numbers";

/** Hotspot rows on this page. The drift page lists all of them. */
const HOTSPOT_ROWS = 10;

interface StructureProps {
  repo: string;
  manifest: Manifest | null;
  pair: PairInfo | null;
  labels: { before: string; after: string };
  /** One more tab after drift and hotspots, for example the verdict ledger of the same pair. */
  extra?: HashTab;
}

/** The drift of the snapshot pair across the cutoff and its emerging hotspots, as two tabs. */
export async function Structure({ repo, manifest, pair, labels, extra }: StructureProps) {
  const items = pair ? await driftItems(repo, pair) : [];
  const hotspots = items.filter((item) => item.type === "hotspot_emerging");
  const { count, direction, exact, exactDirections, total } = driftCounts(manifest, pair, items);
  const hotspotTotal = count("hotspot_emerging");
  const shownHotspots = hotspots.slice(0, HOTSPOT_ROWS);
  const hotspotCoverage = shownCount(shownHotspots.length, hotspotTotal);

  const hotspotColumns: Column<DriftItem>[] = [
    {
      id: "file",
      header: "File",
      cell: (item) => {
        const path = str(item.measures.path);
        const url = path && pair ? githubUrl(manifest?.github, { commit: pair.toCommit, path }) : null;
        return (
          <span className="flex min-w-[min(400px,50vw)] flex-wrap items-baseline gap-x-3 gap-y-0.5">
            <NoteLink repo={repo} id={item.note.id} className="inline-block font-mono text-xs [overflow-wrap:anywhere]" title={item.note.summary}>
              {path || item.title}
            </NoteLink>
            {url ? (
              <a href={url} target="_blank" rel="noreferrer" className="text-xs whitespace-nowrap">
                on GitHub
              </a>
            ) : null}
          </span>
        );
      },
    },
    { id: "before", header: `Value at ${labels.before}`, numeric: true, cell: (item) => show(num(item.measures.before), false, num(item.measures.after)) },
    { id: "after", header: `Value at ${labels.after}`, numeric: true, cell: (item) => show(num(item.measures.after), false, num(item.measures.before)) },
    {
      id: "commits",
      header: "Commits per year",
      numeric: true,
      cell: (item) => (num(item.measures.commits_after) === null ? <span className="text-faint">not stated</span> : `${show(num(item.measures.commits_before))} to ${show(num(item.measures.commits_after))}`),
    },
    { id: "modules", header: "Module", cell: (item) => <ModuleList modules={item.modules} /> },
  ];

  const hotspotsView = (
    <div id="hotspots" className="overflow-hidden rounded-lg bg-card shadow-card">
      <p className="px-5 pt-4 pb-2 text-[13px] text-muted-foreground">
        {pair ? [`Files whose hotspot value rose strongly from ${pair.fromLabel} to ${pair.toLabel}`, hotspotCoverage].filter(Boolean).join(" · ") : "No snapshot pair in the export for this report."}
      </p>
      <DataTable columns={hotspotColumns} rows={shownHotspots} rowKey={(item) => item.note.id} empty={pair ? "No emerging hotspot is listed for this pair." : "No hotspot list for this report."} />
      {pair && hotspots.length > shownHotspots.length ? (
        <p className="border-t px-5 py-3 text-[13px]">
          <AppLink href={`/${repo}/drift?pair=${encodeURIComponent(pair.label)}&show=hotspots#hotspots`}>See the exported hotspots on the drift page</AppLink>
        </p>
      ) : null}
    </div>
  );

  if (!pair) return <div>{hotspotsView}</div>;

  const facts: [string, ReactNode][] = [
    ["Module edges", `${count("new_usage")} new, ${count("edge_removed")} removed`],
    ["Edges that changed", `${count("edge_weight")} in weight, ${count("edge_targets")} in the imports behind them`],
    [
      "Module cycles",
      `${count("cycle_added")} grew or appeared, ${count("cycle_removed")} shrank or went${count("cycle_merged", "cycle_split") > 0 ? `, ${count("cycle_merged")} merged, ${count("cycle_split")} split` : ""}`,
    ],
    [
      "Endpoints",
      `${formatInt(count("api_added"))} added, ${formatInt(count("api_removed"))} removed, ${formatInt(count("api_path_changed"))} with another path, ${formatInt(count("api_changed"))} moved`,
    ],
  ];

  const drift = (
    <div id="drift" className="flex flex-col gap-3 rounded-lg bg-card p-5 shadow-card">
      <p className="text-[13px] text-muted-foreground">
        {formatInt(total)} {exact ? "measured" : "exported"} differences from {pair.fromLabel} to {pair.toLabel}
      </p>
      <dl className="grid grid-cols-1 gap-x-8 text-[13px] sm:grid-cols-2">
        {facts.map(([term, text]) => (
          <div key={term} className="flex items-baseline justify-between gap-4 border-b py-2">
            <dt className="shrink-0 text-muted-foreground">{term}</dt>
            <dd className="text-right">{text}</dd>
          </div>
        ))}
        <div className="flex items-baseline justify-between gap-4 border-b py-2">
          <dt className="shrink-0 text-muted-foreground">{exactDirections ? "Direction" : "Direction of exported items"}</dt>
          <dd className="flex items-baseline gap-4">
            <ToneBadge tone="green">{formatInt(direction("better"))} better</ToneBadge>
            <ToneBadge tone="red">{formatInt(direction("worse"))} worse</ToneBadge>
          </dd>
        </div>
      </dl>
      <AppLink href={`/${repo}/drift?pair=${encodeURIComponent(pair.label)}`} className="text-[13px]">
        Open the drift of {pair.label}
      </AppLink>
    </div>
  );

  return (
    <HashTabs
      label="Drift and hotspots"
      tabs={[
        { value: "drift", label: "Drift across the cutoff", count: formatInt(total), content: drift },
        { value: "hotspots", label: "Emerging hotspots", count: formatInt(hotspotTotal), content: hotspotsView },
        ...(extra ? [extra] : []),
      ]}
    />
  );
}
