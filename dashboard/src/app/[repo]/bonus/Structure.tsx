import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { DataTable, type Column } from "@/components/DataTable";
import { DirectionMark, ModuleList } from "@/components/DriftMarks";
import { Fold } from "@/components/Fold";
import { ModelTag } from "@/components/ModelText";
import { NoteLink } from "@/components/NoteLink";
import { PairBars } from "@/components/PairBars";
import { Panel, type PanelSpan } from "@/components/Panel";
import { Badge } from "@/components/ui/badge";
import { VerdictCell } from "@/components/VerdictCell";
import { ToneBadge } from "@/components/views/ToneBadge";
import { joinClauses } from "@/lib/chartSummary";
import { VERDICT_LABEL, driftCounts, shownCount, type DriftItem, type PairInfo, type Verdict } from "@/lib/drift";
import type { Finding } from "@/lib/findings";
import { formatInt, githubUrl } from "@/lib/format";
import { findingHref, moduleHref } from "@/lib/links";
import { num, str } from "@/lib/payload";
import type { Manifest, Note } from "@/lib/types";
import { cn } from "@/lib/utils";

import { measureLine, tail } from "../drift/shared";
import { percent, plural, show } from "./numbers";
import { BLOCK_LABEL, FOLD_TABLE, PANEL_FOOT } from "./parts";

/** Rows of the largest differences on this page. The drift page lists all of them. */
const LARGEST_ROWS = 4;
/** Hotspots drawn as bars; the rest are in the folded table. */
const HOTSPOT_BARS = 4;
/** One column per drawn hotspot on a wide screen, so three never leave a fourth slot empty; one stays at half width. */
const HOTSPOT_COLUMNS: Record<number, string> = { 1: "", 2: "", 3: "lg:grid-cols-3", 4: "lg:grid-cols-4" };
/** Hotspot rows of the folded table. The drift page lists all of them. */
const HOTSPOT_ROWS = 10;

/** The verdicts in the order of the drift page (Planned.tsx); a value the page does not know counts as goal unknown. */
const VERDICT_ORDER = ["intended", "incidental", "against_goal", "goal_unknown"] as const;
const verdictOf = (verdict: Verdict) => (VERDICT_ORDER.includes(verdict.verdict as (typeof VERDICT_ORDER)[number]) ? verdict.verdict : "goal_unknown");

export type Counts = ReturnType<typeof driftCounts>;

/**
 * A file name or path that may wrap only where a reader would split it: after a slash, before a capital of a
 * camel-case name, before the extension. "AbstractIrisChatSessionService.java" otherwise breaks mid-word on a phone.
 */
function Breakable({ text }: { text: string }) {
  const parts = text.split(/(?<=\/)|(?=[A-Z][a-z])|(?=\.[a-z]+$)/);
  return (
    <>
      {parts.map((part, index) => (
        <span key={`${index}:${part}`}>
          {index > 0 ? <wbr /> : null}
          {part}
        </span>
      ))}
    </>
  );
}

/** The address of the drift page for the pair of the report. */
export const driftHref = (repo: string, pair: PairInfo, rest = "") => `/${repo}/drift?pair=${encodeURIComponent(pair.label)}${rest}`;

/**
 * The plain sentence over the verdict bars: how many of the classified differences a change says it wanted.
 * It is the point that drift is not bad by itself, so it leads with the intended ones even when there are none.
 */
function splitSentence(byVerdict: ReadonlyMap<string, number>, classified: number): string {
  const intended = byVerdict.get("intended") ?? 0;
  const against = byVerdict.get("against_goal") ?? 0;
  const lead =
    intended === 0
      ? `None of the ${formatInt(classified)} classified differences was intended: no change in their modules says it wanted them`
      : `${formatInt(intended)} of the ${formatInt(classified)} classified differences ${intended === 1 ? "was" : "were"} intended: a change in their modules says it wanted ${intended === 1 ? "it" : "them"}`;
  return `${lead}${against > 0 ? `. ${formatInt(against)} ${against === 1 ? "goes" : "go"} against a stated goal` : ""}.`;
}

/**
 * The few largest classified differences, with the largest of each verdict that says something taken first, so
 * an intended difference is not pushed off the list by larger incidental ones. Goal unknown is left out: on the
 * real exports those are mostly the growth of lines and files, which the panel "Growth across the cutoff" draws.
 */
function largest(items: readonly DriftItem[], verdicts: ReadonlyMap<string, Verdict>): DriftItem[] {
  const known = items.filter((item) => {
    const verdict = verdicts.get(item.note.id);
    return verdict !== undefined && verdictOf(verdict) !== "goal_unknown";
  });
  const picked = new Set<DriftItem>();
  for (const value of ["intended", "against_goal", "incidental"]) {
    const first = known.find((item) => verdictOf(verdicts.get(item.note.id) as Verdict) === value);
    if (first && picked.size < LARGEST_ROWS) picked.add(first);
  }
  for (const item of known) if (picked.size < LARGEST_ROWS) picked.add(item);
  // items is largest first, so filtering it keeps that order.
  return known.filter((item) => picked.has(item));
}

interface DriftPanelProps {
  repo: string;
  pair: PairInfo | null;
  items: readonly DriftItem[];
  counts: Counts;
  verdicts: ReadonlyMap<string, Verdict>;
  notes: ReadonlyMap<string, Note>;
  /** The indexed chart of module edges and references is drawn in the growth panel, so this one points there. */
  growthChart: boolean;
  span?: PanelSpan;
}

/** The drift of the snapshot pair across the cutoff: what was measured, which way it went, and what the decision model read of it. */
export function DriftPanel({ repo, pair, items, counts, verdicts, notes, growthChart, span }: DriftPanelProps) {
  if (!pair) {
    return (
      <Panel id="drift" title="Architectural drift" span={span} level={3}>
        <p className="text-[13px] text-muted-foreground">The export holds no snapshot pair for this report, so there is no drift to show.</p>
      </Panel>
    );
  }
  const { count, direction, exact, exactDirections, total } = counts;
  const worse = direction("worse");
  const better = direction("better");
  const neutral = Math.max(0, total - worse - better);

  const facts: [string, ReactNode][] = [
    ["Module edges", `${formatInt(count("new_usage"))} new, ${formatInt(count("edge_removed"))} removed`],
    ["Edges that changed", `${formatInt(count("edge_weight"))} in weight, ${formatInt(count("edge_targets"))} in the imports behind them`],
    [
      "Module cycles",
      `${formatInt(count("cycle_added"))} grew or appeared, ${formatInt(count("cycle_removed"))} shrank or went${count("cycle_merged", "cycle_split") > 0 ? `, ${formatInt(count("cycle_merged"))} merged, ${formatInt(count("cycle_split"))} split` : ""}`,
    ],
    [
      "Endpoints",
      `${formatInt(count("api_added"))} added, ${formatInt(count("api_removed"))} removed, ${formatInt(count("api_path_changed"))} with another path, ${formatInt(count("api_changed"))} moved`,
    ],
  ];

  const classified = items.flatMap((item) => verdicts.get(item.note.id) ?? []);
  const byVerdict = new Map<string, number>();
  for (const verdict of classified) byVerdict.set(verdictOf(verdict), (byVerdict.get(verdictOf(verdict)) ?? 0) + 1);
  const split = VERDICT_ORDER.filter((value) => (byVerdict.get(value) ?? 0) > 0).map((value) => ({ value, count: byVerdict.get(value) ?? 0 }));
  const splitData = joinClauses([`of ${plural(classified.length, "classified difference", "classified differences")}`, ...split.map((entry) => `${formatInt(entry.count)} ${VERDICT_LABEL[entry.value]}`)]);
  const lead = largest(items, verdicts);

  return (
    <Panel
      id="drift"
      title="Architectural drift"
      description={`${plural(total, exact ? "measured difference" : "exported difference", exact ? "measured differences" : "exported differences")} from ${pair.fromLabel} to ${pair.toLabel}`}
      info="drift.diff measures every difference of the module graph, its metrics and endpoints between the two snapshots of the report, and whether a measure got better or worse. The decision model then classifies the largest differences against the changes and decisions of their modules: intended when a change says it wanted the difference, against the goal when it contradicts a stated goal, incidental when changes were read and none says either, goal unknown when there was nothing to read. The counts are measured; the verdicts are the model's reading."
      span={span}
      level={3}
      flush
    >
      <div className="flex min-w-0 flex-col gap-5 px-5 pb-5">
        <dl className="m-0 grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-2 xl:grid-cols-4">
          {facts.map(([term, text]) => (
            <div key={term} className="flex min-w-0 flex-col gap-0.5 border-l-2 border-border pl-3">
              <dt className="text-xs text-muted-foreground">{term}</dt>
              <dd className="m-0 text-[13px] leading-snug text-foreground tabular-nums">{text}</dd>
            </div>
          ))}
        </dl>

        {/* What was measured and what the model read of it on the left, the largest differences as a table on the right. */}
        <div className="grid min-w-0 gap-x-10 gap-y-5 border-t pt-4 lg:grid-cols-12">
          <div className={cn("grid min-w-0 content-start gap-x-8 gap-y-5", lead.length > 0 ? "lg:col-span-4" : "sm:grid-cols-[minmax(0,14rem)_minmax(0,1fr)] lg:col-span-12")}>
            <div className="flex min-w-0 flex-col gap-2.5" data-checky-data={`of ${plural(total, "difference", "differences")}, ${formatInt(worse)} worse, ${formatInt(better)} better, ${formatInt(neutral)} just different`}>
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className={BLOCK_LABEL}>{exactDirections ? "Which way the measures went" : "Which way the exported items went"}</span>
                <Badge variant="det" title="drift.diff set the direction of every difference from the two snapshots">
                  deterministic
                </Badge>
              </div>
              <ul className="m-0 flex list-none flex-wrap gap-x-5 gap-y-1.5 p-0 text-[13px]">
                <li>
                  <ToneBadge tone="red" data-checky-tone="worse">
                    {formatInt(worse)} worse
                  </ToneBadge>
                </li>
                <li>
                  <ToneBadge tone="green" data-checky-tone="better">
                    {formatInt(better)} better
                  </ToneBadge>
                </li>
                <li className="flex items-center gap-1.5 text-muted-foreground">
                  <span className="size-1.5 shrink-0 rounded-full bg-border-strong" aria-hidden="true" />
                  {formatInt(neutral)} neither, just different
                </li>
              </ul>
            </div>

            {classified.length > 0 ? (
              <div className={cn("flex min-w-0 flex-col gap-2.5", lead.length > 0 && "border-t pt-4")} data-checky-data={splitData}>
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className={BLOCK_LABEL}>Was it intended?</span>
                  <ModelTag type="decision_model" />
                </div>
                <p className="text-[13px] leading-snug text-pretty text-foreground">{splitSentence(byVerdict, classified.length)}</p>
                <ul className="m-0 flex list-none flex-col gap-1.5 p-0" aria-label={`Verdicts of the decision model on ${plural(classified.length, "difference", "differences")}`}>
                  {split.map((entry) => (
                    <li key={entry.value} className="grid grid-cols-[6.5rem_minmax(0,1fr)_4.5rem] items-center gap-x-3 text-[13px]">
                      <span className="truncate text-muted-foreground">{VERDICT_LABEL[entry.value]}</span>
                      <span aria-hidden="true" className="block h-2 overflow-hidden rounded-full bg-muted">
                        <i className="block h-full min-w-0.5 rounded-full bg-chart-1" style={{ width: `${((entry.count / classified.length) * 100).toFixed(2)}%` }} />
                      </span>
                      <span className="text-right whitespace-nowrap tabular-nums">
                        <span className="font-medium text-foreground">{formatInt(entry.count)}</span>
                        <span className="text-faint"> {percent(entry.count / classified.length)}</span>
                      </span>
                    </li>
                  ))}
                </ul>
                <p className="text-xs text-faint">verdicts on the {formatInt(classified.length)} largest differences, not a measurement</p>
              </div>
            ) : (
              <p className="text-[13px] text-muted-foreground">The decision model classified none of the differences of this pair, so the export does not say which were intended.</p>
            )}
          </div>

          {lead.length > 0 ? (
            <div className="flex min-w-0 flex-col max-lg:border-t max-lg:pt-4 lg:col-span-8">
              <span className={cn(BLOCK_LABEL, "pb-2")}>The largest classified differences</span>
              {/* A table on a wide panel, so verdicts and directions line up in columns; stacked on a phone. */}
              <div role="table" aria-label="The largest classified differences" className="grid min-w-0 grid-cols-1 sm:grid-cols-[minmax(0,1fr)_auto_5rem] sm:gap-x-6">
                <div role="row" className="hidden pb-1.5 text-xs text-muted-foreground sm:col-span-3 sm:grid sm:grid-cols-subgrid">
                  <span role="columnheader">Difference</span>
                  <span role="columnheader">Verdict of the model</span>
                  <span role="columnheader">Direction</span>
                </div>
                {lead.map((item) => (
                  <div key={item.note.id} role="row" className="grid min-w-0 gap-y-1.5 border-t py-2.5 sm:col-span-3 sm:grid-cols-subgrid sm:items-start">
                    <span role="rowheader" className="flex min-w-0 flex-col gap-0.5">
                      <NoteLink repo={repo} id={item.note.id} className="text-[13px] leading-snug font-medium text-foreground [overflow-wrap:anywhere] hover:text-primary hover:underline" title={item.note.summary}>
                        {item.title}
                      </NoteLink>
                      {measureLine(item) ? <span className="font-mono text-xs text-muted-foreground [overflow-wrap:anywhere]">{measureLine(item)}</span> : null}
                    </span>
                    <span role="cell" className="min-w-0">
                      <VerdictCell repo={repo} verdict={verdicts.get(item.note.id)} notes={notes} compact />
                    </span>
                    {/* The badge clips its own last letter by a pixel at this size ("neutra"); the cell lets it show. */}
                    <span role="cell" className="[&_[data-slot=badge]]:overflow-visible">
                      <DirectionMark direction={item.direction} />
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      </div>

      <p className={PANEL_FOOT}>
        <AppLink href={driftHref(repo, pair, "#largest")}>Open the drift of {pair.label}</AppLink>
        <AppLink href={driftHref(repo, pair, "#graph")}>See it on the module graph</AppLink>
        {growthChart ? <a href="#growth">Module edges and references over time</a> : null}
      </p>
    </Panel>
  );
}

interface HotspotsPanelProps {
  repo: string;
  manifest: Manifest | null;
  pair: PairInfo | null;
  items: readonly DriftItem[];
  counts: Counts;
  /** Hotspot findings at the later snapshot of the pair, to link a file to its finding. */
  findings: readonly Finding[];
  labels: { before: string; after: string };
  span?: PanelSpan;
}

/** The files that became hotspots across the cutoff, the rise of each drawn as two bars. */
export function HotspotsPanel({ repo, manifest, pair, items, counts, findings, labels, span }: HotspotsPanelProps) {
  const hotspots = items.filter((item) => item.type === "hotspot_emerging");
  const total = counts.count("hotspot_emerging");
  const findingOf = (path: string) => (path ? findings.find((finding) => finding.files.includes(path) || finding.locations.some((location) => location.path === path)) : undefined);
  const gitHubOf = (path: string) => (path && pair ? githubUrl(manifest?.github, { commit: pair.toCommit, path }) : null);

  if (!pair || total === 0 || hotspots.length === 0) {
    return (
      <Panel id="hotspots" title="Emerging hotspots" span={span} level={3}>
        <p className="text-[13px] text-muted-foreground">
          {!pair
            ? "The export holds no snapshot pair for this report."
            : total > 0
              ? `The export counts ${plural(total, "emerging hotspot", "emerging hotspots")} for ${pair.label} but does not list them one by one.`
              : `No file became a hotspot from ${pair.fromLabel} to ${pair.toLabel}.`}
        </p>
      </Panel>
    );
  }

  const drawn = hotspots.slice(0, HOTSPOT_BARS);
  const rows = hotspots.slice(0, HOTSPOT_ROWS);
  const columns: Column<DriftItem>[] = [
    {
      id: "file",
      header: "File",
      cell: (item) => {
        const path = str(item.measures.path);
        const url = gitHubOf(path);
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

  return (
    <Panel
      id="hotspots"
      title="Emerging hotspots"
      description={`${plural(total, "file", "files")} rose strongly from ${pair.fromLabel} to ${pair.toLabel}`}
      info="The hotspot value of a file is the product of two ranks within the repository, from 0 to 1: how often it changed in the twelve months before a snapshot, and how complex it is. drift.diff lists a file when the value rose strongly between the two snapshots; a renamed or new file is never listed, and in a quiet repository a few commits can be enough. Both values are measured, and the bars start at zero on the full 0 to 1 scale."
      span={span}
      level={3}
      flush
    >
      <ul className={cn("m-0 grid list-none grid-cols-1 gap-x-8 gap-y-6 px-5 pb-5 sm:grid-cols-2", HOTSPOT_COLUMNS[drawn.length])}>
        {drawn.map((item) => {
          const path = str(item.measures.path);
          const before = num(item.measures.before);
          const after = num(item.measures.after);
          const commitsBefore = num(item.measures.commits_before);
          const commitsAfter = num(item.measures.commits_after);
          const finding = findingOf(path);
          const url = gitHubOf(path);
          const name = path ? tail(path, 1) : item.title;
          return (
            <li key={item.note.id} className="flex min-w-0 flex-col gap-1.5">
              <PairBars
                label={name}
                labelNode={<Breakable text={name} />}
                hint={
                  <>
                    {path ? <Breakable text={tail(path, 3)} /> : null}
                    {path && commitsAfter !== null ? " · " : null}
                    {commitsAfter !== null ? `${show(commitsBefore)} to ${show(commitsAfter)} commits a year` : null}
                  </>
                }
                max={1}
                delta={before !== null && after !== null ? `${show(before, false, after)} to ${show(after, false, before)}` : undefined}
                summary={`${name}: hotspot value ${show(before, false, after) || "?"} at ${labels.before}, ${show(after, false, before) || "?"} at ${labels.after}`}
                bars={[
                  { label: labels.before, value: before, text: before === null ? "not stated" : show(before, false, after), tone: "compare" },
                  { label: labels.after, value: after, text: after === null ? "not stated" : show(after, false, before), tone: "main" },
                ]}
              />
              <span className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 text-xs">
                <NoteLink repo={repo} id={item.note.id} title={item.note.summary}>
                  Evidence<span className="sr-only">: {name}</span>
                </NoteLink>
                {finding ? (
                  <AppLink href={findingHref(repo, finding.id)} title={finding.title}>
                    Finding
                  </AppLink>
                ) : null}
                {item.modules.slice(0, 2).map((module) => (
                  <AppLink key={module} href={moduleHref(repo, module, pair.to ? pair.toLabel : undefined)} className="font-mono" title={`Open module ${module} on the module map`}>
                    {module}
                  </AppLink>
                ))}
                {url ? (
                  <a href={url} target="_blank" rel="noreferrer">
                    on GitHub
                  </a>
                ) : null}
              </span>
            </li>
          );
        })}
      </ul>
      {/* The link sits on the line of the fold's summary, so the footer is one row while the table is closed and the table opens below both. */}
      <div className={cn(PANEL_FOOT, "relative")}>
        {hotspots.length > drawn.length ? (
          <Fold summary="All as a table" count={shownCount(rows.length, total) || formatInt(total)} className="basis-full" contentClassName={FOLD_TABLE}>
            <DataTable columns={columns} rows={rows} rowKey={(item) => item.note.id} empty="No emerging hotspot is listed for this pair." />
          </Fold>
        ) : null}
        <AppLink href={driftHref(repo, pair, "&show=hotspots#hotspots")} className={hotspots.length > drawn.length ? "absolute top-3 right-5" : undefined}>
          {total > drawn.length ? `See all ${formatInt(total)} on the drift page` : "See them on the drift page"}
        </AppLink>
      </div>
    </Panel>
  );
}
