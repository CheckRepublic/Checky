import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { DataTable, type Column } from "@/components/DataTable";
import { DirectionMark, ModuleList, VerdictChip } from "@/components/DriftMarks";
import { Fold } from "@/components/Fold";
import { ModelTag } from "@/components/ModelText";
import { NoteLink } from "@/components/NoteLink";
import { Panel, type PanelSpan } from "@/components/Panel";
import { Badge } from "@/components/ui/badge";
import { ToneBadge } from "@/components/views/ToneBadge";
import { joinClauses } from "@/lib/chartSummary";
import { VERDICT_LABEL, driftCounts, shownCount, sourceLabel, type DriftItem, type PairInfo, type Verdict } from "@/lib/drift";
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
const LARGEST_ROWS = 3;
/** Hotspots drawn as rows; the rest are in the folded table. */
const HOTSPOT_BARS = 5;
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

/** What the full table on the drift page says under a difference: its measure, the model's confidence and what the verdict rests on. */
function rowTitle(item: DriftItem, verdict: Verdict | undefined, notes: ReadonlyMap<string, Note>): string {
  const basis = (verdict?.basis ?? []).map((id) => notes.get(id)).filter((note): note is Note => note !== undefined);
  return [
    measureLine(item),
    verdict ? `${VERDICT_LABEL[verdict.verdict] ?? verdict.verdict}${verdict.confidence != null ? `, confidence ${verdict.confidence.toFixed(2)}` : ""}` : "",
    verdict ? (basis.length > 0 ? `based on ${basis.map(sourceLabel).join(", ")}` : "no change or decision found") : "",
    item.note.summary,
  ]
    .filter(Boolean)
    .join("\n");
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
      // In the header, not a footer row of their own: the panel is long enough without one more line. The
      // header keeps its actions at their natural width, so on a phone the cap on the viewport lets them wrap.
      actions={
        <span className="flex max-w-[calc(100vw-5rem)] flex-wrap gap-x-4 gap-y-1 text-[13px]">
          <AppLink href={driftHref(repo, pair, "#largest")}>Open the drift of {pair.label}</AppLink>
          <AppLink href={driftHref(repo, pair, "#graph")}>See it on the module graph</AppLink>
          {growthChart ? <a href="#growth">Module edges and references over time</a> : null}
        </span>
      }
      info="drift.diff measures every difference of the module graph, its metrics and endpoints between the two snapshots of the report, and whether a measure got better or worse. The decision model then classifies the largest differences against the changes and decisions of their modules: intended when a change says it wanted the difference, against the goal when it contradicts a stated goal, incidental when changes were read and none says either, goal unknown when there was nothing to read. The counts are measured; the verdicts are the model's reading."
      span={span}
      level={3}
      flush
    >
      <div className="flex min-w-0 flex-col gap-4 px-5 pb-5">
        {/* What drift.diff measured, in one row: the directions first, then the counts by kind. */}
        <div className="flex min-w-0 flex-wrap items-center gap-x-6 gap-y-2 text-[13px]">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1" data-checky-data={`of ${plural(total, "difference", "differences")}, ${formatInt(worse)} worse, ${formatInt(better)} better, ${formatInt(neutral)} just different`}>
            <span className="sr-only">{exactDirections ? "Which way the measures went:" : "Which way the exported items went:"}</span>
            <ToneBadge tone="red" data-checky-tone="worse">
              {formatInt(worse)} worse
            </ToneBadge>
            <ToneBadge tone="green" data-checky-tone="better">
              {formatInt(better)} better
            </ToneBadge>
            <span className="flex items-center gap-1.5 text-muted-foreground">
              <span className="size-1.5 shrink-0 rounded-full bg-border-strong" aria-hidden="true" />
              {formatInt(neutral)} neither, just different
            </span>
            <Badge variant="det" title={`drift.diff set the direction of every ${exactDirections ? "measured difference" : "exported item"} from the two snapshots`}>
              deterministic
            </Badge>
          </div>
          <dl className="m-0 flex min-w-0 flex-wrap gap-x-5 gap-y-1">
            {facts.map(([term, text]) => (
              <div key={term} className="flex min-w-0 gap-1.5">
                <dt className="text-muted-foreground">{term}</dt>
                <dd className="m-0 text-foreground tabular-nums">{text}</dd>
              </div>
            ))}
          </dl>
        </div>

        {/* What the model read of the drift on the left, the largest differences on the right. */}
        <div className="grid min-w-0 gap-x-10 gap-y-5 border-t pt-4 lg:grid-cols-12">
          {classified.length > 0 ? (
            <div className={cn("flex min-w-0 flex-col gap-2.5", lead.length > 0 ? "lg:col-span-5" : "lg:col-span-12 lg:max-w-xl")} data-checky-data={splitData}>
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
            <p className="text-[13px] text-muted-foreground lg:col-span-12">The decision model classified none of the differences of this pair, so the export does not say which were intended.</p>
          )}

          {lead.length > 0 ? (
            <div className="flex min-w-0 flex-col max-lg:border-t max-lg:pt-4 lg:col-span-7">
              <span className={cn(BLOCK_LABEL, "pb-1.5")}>The largest classified differences</span>
              {/* One line per difference; its measure and what the verdict rests on are in the title of its name and in the linked notes. */}
              <div role="table" aria-label="The largest classified differences" className="grid min-w-0 grid-cols-[minmax(0,1fr)_auto] gap-x-4 sm:grid-cols-[minmax(0,1fr)_auto_4.5rem]">
                {lead.map((item) => {
                  const verdict = verdicts.get(item.note.id);
                  return (
                    <div key={item.note.id} role="row" className="col-span-2 grid min-w-0 grid-cols-subgrid items-center gap-y-1 border-t py-2 sm:col-span-3">
                      <span role="rowheader" className="col-span-2 min-w-0 sm:col-span-1">
                        <NoteLink repo={repo} id={item.note.id} className="block text-[13px] leading-snug font-medium text-foreground hover:text-primary hover:underline sm:truncate" title={rowTitle(item, verdict, notes)}>
                          {item.title}
                        </NoteLink>
                      </span>
                      <span role="cell" className="min-w-0">
                        {verdict ? (
                          <NoteLink repo={repo} id={verdict.note.id}>
                            <VerdictChip value={verdict.verdict} label={VERDICT_LABEL[verdict.verdict] ?? verdict.verdict} />
                          </NoteLink>
                        ) : null}
                      </span>
                      {/* The badge clips its own last letter by a pixel at this size ("neutra"); the cell lets it show. */}
                      <span role="cell" className="[&_[data-slot=badge]]:overflow-visible">
                        <DirectionMark direction={item.direction} />
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          ) : null}
        </div>
      </div>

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

/** The files that became hotspots across the cutoff, one compact row each with the rise drawn as two thin bars. */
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
      actions={
        <AppLink href={driftHref(repo, pair, "&show=hotspots#hotspots")} className="text-[13px]">
          {total > drawn.length ? `See all ${formatInt(total)} on the drift page` : "See them on the drift page"}
        </AppLink>
      }
      info="The hotspot value of a file is the product of two ranks within the repository, from 0 to 1: how often it changed in the twelve months before a snapshot, and how complex it is. drift.diff lists a file when the value rose strongly between the two snapshots; a renamed or new file is never listed, and in a quiet repository a few commits can be enough. Both values are measured, and the bars start at zero on the full 0 to 1 scale."
      span={span}
      level={3}
      flush
    >
      {/* One row per file: name, the two values in words and as two thin bars on the fixed 0 to 1 scale, commits, links. */}
      <ul className="m-0 grid list-none grid-cols-1 px-5 pb-3 lg:grid-cols-[minmax(0,1.3fr)_auto_minmax(8rem,1fr)_auto_auto] lg:gap-x-6">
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
            <li
              key={item.note.id}
              className="grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1.5 border-t py-2.5 first:border-t-0 lg:col-span-5 lg:grid-cols-subgrid lg:gap-x-6"
              data-checky-data={`${name}: hotspot value ${show(before, false, after) || "?"} at ${labels.before}, ${show(after, false, before) || "?"} at ${labels.after}`}
            >
              <span className="flex min-w-0 flex-col">
                <span className="text-[13px] font-medium text-foreground [overflow-wrap:anywhere]" title={path || undefined}>
                  <Breakable text={name} />
                </span>
                {path ? (
                  <span className="truncate text-xs text-faint" title={path}>
                    {tail(path, 3)}
                  </span>
                ) : null}
              </span>
              <span className="text-[13px] font-semibold whitespace-nowrap text-foreground tabular-nums">
                {show(before, false, after) || "?"} → {show(after, false, before) || "?"}
              </span>
              {/* Two thin bars, the earlier value in the lighter tint, so the rise reads without a label row per bar. */}
              <span className="col-span-2 flex flex-col gap-0.5 lg:col-span-1" aria-hidden="true">
                {[
                  { value: before, tone: "bg-chart-1/40" },
                  { value: after, tone: "bg-chart-1" },
                ].map((bar, index) => (
                  <span key={index} className="block h-1.5 overflow-hidden rounded-full bg-muted">
                    {bar.value !== null ? <i className={cn("block h-full min-w-0.5 rounded-full", bar.tone)} style={{ width: `${(Math.min(1, Math.max(0, bar.value)) * 100).toFixed(2)}%` }} /> : null}
                  </span>
                ))}
              </span>
              <span className="text-xs whitespace-nowrap text-muted-foreground tabular-nums">{commitsAfter !== null ? `${show(commitsBefore)} to ${show(commitsAfter)} commits a year` : ""}</span>
              <span className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 text-xs lg:justify-end">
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
      {hotspots.length > drawn.length ? (
        <div className={PANEL_FOOT}>
          <Fold summary="All as a table" count={shownCount(rows.length, total) || formatInt(total)} className="basis-full" contentClassName={FOLD_TABLE}>
            <DataTable columns={columns} rows={rows} rowKey={(item) => item.note.id} empty="No emerging hotspot is listed for this pair." />
          </Fold>
        </div>
      ) : null}
    </Panel>
  );
}
