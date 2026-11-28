import type { Metadata } from "next";
import { Suspense, type ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { DataTable, type Column } from "@/components/DataTable";
import { DirectionMark, LocationList, Magnitude, ModuleList } from "@/components/DriftMarks";
import { EmptyState } from "@/components/EmptyState";
import { HashTabs, type HashTab } from "@/components/HashTabs";
import { NoteLink } from "@/components/NoteLink";
import { PageGrid } from "@/components/PageGrid";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { RankNumeral } from "@/components/ScoreBadge";
import { Segmented } from "@/components/Segmented";
import { Tiles } from "@/components/Tiles";
import { VerdictCell } from "@/components/VerdictCell";
import { ChangeHabits } from "@/components/views/ChangeHabits";
import { DiffGraph } from "@/components/views/DiffGraph";
import { ToneBadge } from "@/components/views/ToneBadge";
import { formatNumber } from "@/components/views/values";
import { getManifest, getNoteIndex, getNotes } from "@/lib/board";
import {
  API_TYPES,
  DRIFT_GROUPS,
  changepoints,
  codeLines,
  driftCounts,
  driftItems,
  driftVerdicts,
  linkedChanges,
  listPairs,
  pickPair,
  pullRequestUrl,
  repoTrend,
  shownCount,
  sourceLabel,
  sourceTitle,
  toItem,
  type Changepoint,
  type CodeLine,
  type DriftItem,
} from "@/lib/drift";
import { formatDate, formatInt, lineRange, shortCommit } from "@/lib/format";
import { num, recList, str, strList } from "@/lib/payload";
import type { Note } from "@/lib/types";
import { cn } from "@/lib/utils";

import { ChangeGroups, type ChangeGroup } from "./ChangeGroups";
import { FollowHash } from "./FollowHash";
import { OverTime } from "./OverTime";

export const metadata: Metadata = { title: "Drift" };

const single = (value: string | string[] | undefined) => (Array.isArray(value) ? value[0] : value);

/** Items in the lead list. */
const LEAD = 10;
/** Rows of a group before the reader asks for all. */
const GROUP_ROWS = 6;
/** Rows of the two short lists before the reader asks for all. */
const SHORT_ROWS = 5;
/** Modules in the table of endpoints before the reader asks for all. */
const API_MODULES = 10;
const NO_MODULE = "(no module)";

const TYPE_LABEL: Record<string, string> = {
  new_usage: "new usage",
  edge_removed: "removed edge",
  edge_weight: "edge weight",
  edge_targets: "changed imports",
  cycle_added: "cycle grew or appeared",
  cycle_removed: "cycle shrank or went",
  cycle_merged: "cycles merged",
  cycle_split: "cycle split",
  api_path_unresolved: "endpoint paths not resolved",
  metric_delta: "metric",
  hotspot_emerging: "emerging hotspot",
  api_added: "endpoint added",
  api_removed: "endpoint removed",
  api_changed: "endpoint moved",
};

/** The numbers behind one drift item that its title does not state, as one line. */
function measureLine(item: DriftItem): string {
  const m = item.measures;
  const value = (key: string) => {
    const number = num(m[key]);
    return number === null ? "?" : formatNumber(number);
  };
  switch (item.type) {
    case "new_usage":
      return `${value("weight_after")} references`;
    case "edge_removed":
      return `${value("weight_before")} references before`;
    case "edge_weight":
      return "";
    case "edge_targets":
      return `${value("weight_before")} references before, ${value("weight_after")} now`;
    case "cycle_added":
    case "cycle_removed": {
      const moved = strList(m.joined).length || strList(m.left).length;
      return `${strList(m.modules).length} modules${moved ? `, ${moved} ${item.type === "cycle_added" ? "joined" : "left"}` : ""}`;
    }
    case "cycle_merged":
    case "cycle_split": {
      // one list of modules per cycle on each side
      const cycles = (key: string) => (Array.isArray(m[key]) ? (m[key] as unknown[]).length : 0);
      const moved = item.type === "cycle_merged" ? strList(m.joined).length : strList(m.left).length;
      return `${cycles("modules_before")} ${cycles("modules_before") === 1 ? "cycle" : "cycles"} before, ${cycles("modules_after")} now${moved ? `, ${moved} ${item.type === "cycle_merged" ? "joined" : "left all cycles"}` : ""}`;
    }
    case "metric_delta": {
      // a metric that is not defined at one snapshot has no value there and no change in percent
      const side = (key: string) => (num(m[key]) === null ? "not defined" : value(key));
      const relative = num(m.relative);
      return `${str(m.metric)}: ${side("before")} to ${side("after")}${relative !== null ? ` (${relative > 0 ? "+" : ""}${Math.round(relative * 100)}%)` : ""}`;
    }
    case "api_path_unresolved":
      return `${value("count_before")} entries before, ${value("count_after")} now`;
    case "hotspot_emerging":
      return `hotspot value ${value("before")} to ${value("after")}`;
    default:
      return "";
  }
}

const tail = (path: string, parts = 2) => path.split("/").slice(-parts).join("/");

const API_CHANGE = {
  api_added: "added",
  api_removed: "removed",
  api_changed: "moved",
} as const;

interface ApiModule {
  module: string;
  added: number;
  removed: number;
  moved: number;
}

const linkSmall = "text-[13px] whitespace-nowrap";
const measureClass = "font-mono text-xs text-muted-foreground [overflow-wrap:anywhere]";
// Row titles are the content of the list, so they read as text and only turn into a link on hover.
const titleLink = "text-[13px] leading-snug font-semibold text-foreground [overflow-wrap:anywhere] hover:text-primary hover:underline";

export default async function DriftPage(props: PageProps<"/[repo]/drift">) {
  const [{ repo }, searchParams] = await Promise.all([props.params, props.searchParams]);
  const [manifest, pairs] = await Promise.all([getManifest(repo), listPairs(repo)]);
  const pair = pickPair(pairs, single(searchParams.pair));

  if (!pair) {
    return (
      <div className="flex flex-col gap-6">
        <PageHeader title="Drift" />
        <EmptyState title="No pair of snapshots" command="checky run">
          <p>Drift compares two snapshots of the code. This export holds {manifest?.snapshots.length ?? 0} snapshots and no pair.</p>
        </EmptyState>
      </div>
    );
  }

  const [pairItems, verdicts, points, trend, index, surfaces, decisions] = await Promise.all([
    driftItems(repo, pair),
    driftVerdicts(repo),
    changepoints(repo),
    repoTrend(repo),
    getNoteIndex(repo),
    getNotes(repo, "api.surface"),
    getNotes(repo, "adr"),
  ]);
  const github = manifest?.github;
  const scopeParam = single(searchParams.graph);
  const scope = scopeParam === "all" || scopeParam === "changes" ? scopeParam : undefined;
  const open = single(searchParams.show) ?? "";
  const apiModule = single(searchParams.api) ?? "";

  /** An address of this page that keeps the pair and changes what is expanded. */
  const href = (change: { show?: string; api?: string }, anchor: string) => {
    const params = new URLSearchParams({ pair: pair.label });
    if (scope) params.set("graph", scope);
    const show = "show" in change ? change.show : open;
    const api = "api" in change ? change.api : apiModule;
    if (show) params.set("show", show);
    if (api) params.set("api", api);
    return `/${repo}/drift?${params.toString()}#${anchor}`;
  };

  const items = pairItems.filter((item) => item.type !== "api_path_unresolved");
  const { count, direction, exact, exactDirections, total } = driftCounts(manifest, pair, items);
  const differenceCount = `${formatInt(total)} ${exact ? "measured" : "exported"} ${total === 1 ? "difference" : "differences"}`;
  const better = items.filter((item) => item.direction === "better");
  const worse = items.filter((item) => item.direction === "worse");
  const lead = items.slice(0, LEAD);
  const leadCode = new Map<string, CodeLine[]>(await Promise.all(lead.map(async (item) => [item.note.id, await codeLines(repo, item.note.id)] as const)));

  /** Lines of a removed thing exist at the earlier commit only. */
  const commitOf = (item: DriftItem) => (item.type === "edge_removed" || item.type === "api_removed" || item.type === "cycle_removed" ? pair.fromCommit : pair.toCommit);

  const changeLinks = (item: DriftItem): ReactNode => {
    const changes = linkedChanges(verdicts.get(item.note.id), index);
    if (changes.length === 0) return null;
    return (
      <ul className="m-0 flex list-none flex-col gap-0.5 p-0 text-xs" aria-label="Changes merged between the two snapshots in the modules of this item">
        {changes.slice(0, 2).map((change) => {
          const url = pullRequestUrl(github, change);
          return (
            <li key={change.id} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
              <NoteLink repo={repo} id={change.id} className="font-mono text-xs whitespace-nowrap" title="Open the change note with its trace">
                {sourceLabel(change)}
              </NoteLink>
              <span className="text-muted-foreground [overflow-wrap:anywhere]">{sourceTitle(change)}</span>
              {url ? (
                <a href={url} target="_blank" rel="noreferrer" className="whitespace-nowrap">
                  on GitHub
                </a>
              ) : null}
            </li>
          );
        })}
        {changes.length > 2 ? <li className="text-faint">and {changes.length - 2} more linked changes, listed with the verdict</li> : null}
      </ul>
    );
  };

  /** What an edge_targets item is about: which imports came and which went. */
  const imports = (item: DriftItem): ReactNode => {
    if (item.type !== "edge_targets") return null;
    const added = recList(item.measures.added);
    const removed = recList(item.measures.removed);
    const more = (shown: number, total: number | null) => (total !== null && total > shown ? <span className="text-faint">and {formatInt(total - shown)} more</span> : null);
    const row = (label: string, entries: typeof added, verb: string, totalCount: number | null) => (
      <div className="grid grid-cols-[7rem_minmax(0,1fr)] items-baseline gap-x-3">
        <dt className="text-faint">{label}</dt>
        <dd className="m-0 flex min-w-0 flex-wrap gap-x-3 gap-y-0.5 [overflow-wrap:anywhere]">
          {entries.slice(0, 2).map((entry) => (
            <span key={`${str(entry.src_file)}>${str(entry.dst_file)}`} className="font-mono" title={`${str(entry.src_file)} ${verb} ${str(entry.dst_file)}`}>
              {tail(str(entry.dst_file), 3)}
            </span>
          ))}
          {more(Math.min(2, entries.length), totalCount)}
        </dd>
      </div>
    );
    return (
      <dl className="m-0 flex flex-col gap-0.5 text-xs">
        {added.length > 0 ? row("now imports", added, "imports", num(item.measures.added_count)) : null}
        {removed.length > 0 ? row("no longer imports", removed, "imported", num(item.measures.removed_count)) : null}
      </dl>
    );
  };

  const codeOf = (item: DriftItem): ReactNode => {
    const lines = leadCode.get(item.note.id) ?? [];
    if (lines.length === 0) return item.locations.length > 0 ? <LocationList locations={item.locations} github={github} commit={commitOf(item)} max={2} /> : null;
    return (
      <ul className="m-0 flex w-full list-none flex-col gap-1.5 p-0 text-xs">
        {lines.slice(0, 2).map((line) => (
          <li key={line.id} className="flex min-w-0 flex-col gap-1">
            <span className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5 font-mono text-xs">
              {line.url ? (
                <a href={line.url} target="_blank" rel="noreferrer" title={`${line.path}: open the line on GitHub`}>
                  {tail(line.path, 1)} {lineRange(line.start, line.end)}
                </a>
              ) : (
                <span>
                  {tail(line.path, 1)} {lineRange(line.start, line.end)}
                </span>
              )}
              <NoteLink repo={repo} id={line.id} className="font-sans text-xs text-faint!" title="Open the code.span note with its trace">
                note
              </NoteLink>
            </span>
            <code className="block max-w-full overflow-x-auto rounded-md bg-code-bg px-2.5 py-1.5 font-mono text-xs whitespace-pre text-code-fg">{line.text.split("\n")[0]?.trim()}</code>
          </li>
        ))}
        {lines.length > 2 ? <li className="text-faint">and {lines.length - 2} more lines in the note of this item</li> : null}
      </ul>
    );
  };

  // The decision model classifies only the largest items, so "not classified" on every other row was noise.
  const verdictOf = (item: DriftItem, compact: boolean): ReactNode =>
    verdicts.has(item.note.id) ? <VerdictCell repo={repo} verdict={verdicts.get(item.note.id)} notes={index} compact={compact} /> : null;

  const columns: Column<DriftItem>[] = [
    {
      id: "title",
      header: "Change",
      headerClassName: "w-[32%]",
      cell: (item) => (
        <span className="flex min-w-0 flex-col items-start gap-0.5">
          <NoteLink repo={repo} id={item.note.id} className={titleLink} title={item.note.summary}>
            {item.title}
          </NoteLink>
          {measureLine(item) ? <span className={measureClass}>{measureLine(item)}</span> : null}
        </span>
      ),
    },
    { id: "direction", header: "Direction", headerClassName: "w-[9%]", nowrap: true, cell: (item) => <DirectionMark direction={item.direction} /> },
    { id: "magnitude", header: "Share", headerClassName: "w-[11%]", nowrap: true, cell: (item) => <Magnitude value={item.magnitude} /> },
    { id: "modules", header: "Modules", headerClassName: "w-[15%]", cell: (item) => <ModuleList modules={item.modules} max={4} /> },
    { id: "verdict", header: "Verdict", headerClassName: "w-[16%]", cell: (item) => verdictOf(item, true) },
    { id: "code", header: "Code", headerClassName: "w-[17%]", cell: (item) => <LocationList locations={item.locations} github={github} commit={commitOf(item)} max={1} /> },
  ];

  // Per-module rows describe the endpoints for which the export has detail.
  const apiItems = items.filter((item) => API_TYPES.includes(item.type));
  const apiTotal = count(...API_TYPES);
  const apiCoverage = shownCount(apiItems.length, apiTotal);
  // endpoints whose path could not be resolved are left out of the comparison: say how many
  const unresolved = pairItems.find((item) => item.type === "api_path_unresolved") ?? null;
  const moduleOf = (item: DriftItem) => item.modules[0] ?? NO_MODULE;
  const byModule = new Map<string, ApiModule>();
  for (const item of apiItems) {
    const key = moduleOf(item);
    let entry = byModule.get(key);
    if (!entry) {
      entry = { module: key, added: 0, removed: 0, moved: 0 };
      byModule.set(key, entry);
    }
    if (item.type === "api_added") entry.added++;
    else if (item.type === "api_removed") entry.removed++;
    else entry.moved++;
  }
  const apiModules = [...byModule.values()].sort((a, b) => b.added + b.removed + b.moved - (a.added + a.removed + a.moved) || a.module.localeCompare(b.module));
  const apiModuleRows = open === "api" ? apiModules : apiModules.slice(0, API_MODULES);
  const apiModuleCoverage = shownCount(apiModuleRows.length, apiModules.length);
  const apiRows = apiItems
    .filter((item) => moduleOf(item) === apiModule)
    .sort((a, b) => API_TYPES.indexOf(a.type) - API_TYPES.indexOf(b.type) || str(a.measures.path).localeCompare(str(b.measures.path)) || a.note.id.localeCompare(b.note.id));

  const zero = <span className="text-faint">0</span>;
  const apiModuleColumns: Column<ApiModule>[] = [
    { id: "module", header: "Module", headerClassName: "w-[34%]", cell: (row) => <span className="font-mono text-xs">{row.module}</span> },
    { id: "added", header: "Added", numeric: true, cell: (row) => (row.added ? formatInt(row.added) : zero) },
    { id: "removed", header: "Removed", numeric: true, cell: (row) => (row.removed ? formatInt(row.removed) : zero) },
    { id: "moved", header: "Moved", numeric: true, cell: (row) => (row.moved ? formatInt(row.moved) : zero) },
    {
      id: "open",
      header: "Endpoints",
      cell: (row) =>
        row.module === apiModule ? (
          <AppLink href={href({ api: "" }, "api")} scroll={false} className={linkSmall}>
            Hide
          </AppLink>
        ) : (
          <AppLink href={href({ api: row.module }, "api-endpoints")} className={linkSmall}>
            Show {formatInt(row.added + row.removed + row.moved)}
          </AppLink>
        ),
    },
  ];

  const apiColumns: Column<DriftItem>[] = [
    {
      id: "change",
      header: "Change",
      nowrap: true,
      cell: (item) => <span className="text-muted-foreground">{API_CHANGE[item.type as keyof typeof API_CHANGE]}</span>,
    },
    {
      id: "endpoint",
      header: "Endpoint",
      cell: (item) => (
        <NoteLink repo={repo} id={item.note.id} className="font-mono text-xs [overflow-wrap:anywhere]">
          <b className="font-semibold">{str(item.measures.method)}</b> {str(item.measures.path) || item.title}
        </NoteLink>
      ),
    },
    {
      id: "handler",
      header: "Handler",
      cell: (item) => {
        const before = str(item.measures.handler_before);
        return (
          <span className="flex min-w-0 flex-col items-start gap-0.5">
            <span className="font-mono text-xs">{str(item.measures.handler) || "unknown"}</span>
            {before ? <span className={measureClass}>before: {before} in {tail(str(item.measures.file_before), 1)}</span> : null}
          </span>
        );
      },
    },
    {
      id: "code",
      header: "Code",
      cell: (item) => {
        const file = str(item.measures.file);
        const line = num(item.measures.line);
        const places = item.locations.length > 0 ? item.locations : file ? [{ path: file, start: line, end: line, role: "" }] : [];
        return <LocationList locations={places.map((place) => ({ ...place, role: "" }))} github={github} commit={commitOf(item)} max={1} />;
      },
    },
  ];

  const surfaceAt = (commit: string, frame: string | undefined) =>
    surfaces.find((note) => note.frame === frame) ?? surfaces.find((note) => str(note.payload.commit) === commit && commit !== "");
  const surfaceBefore = surfaceAt(pair.fromCommit, pair.from?.frame);
  const surfaceAfter = surfaceAt(pair.toCommit, pair.to?.frame);

  const shortList = (list: readonly DriftItem[], id: "better" | "worse", empty: string) => {
    const measured = direction(id);
    if (measured === 0) return <p className="text-[13px] text-muted-foreground">{empty}</p>;
    const all = open === id;
    const rows = all ? list : list.slice(0, SHORT_ROWS);
    const coverage = shownCount(rows.length, measured);
    return (
      <>
        <ul className="m-0 flex list-none flex-col divide-y divide-border p-0">
          {rows.map((item) => (
            <li key={item.note.id} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1.5 py-2.5 first:pt-0 last:pb-0">
              <span className="flex min-w-0 flex-[1_1_14rem] flex-col gap-0.5">
                <NoteLink repo={repo} id={item.note.id} className={titleLink} title={item.note.summary}>
                  {item.title}
                </NoteLink>
                {measureLine(item) ? <span className={measureClass}>{measureLine(item)}</span> : null}
              </span>
              <span className="flex flex-[0_1_11rem] flex-col items-start gap-1">
                <Magnitude value={item.magnitude} label="of the system" />
                {verdictOf(item, true)}
              </span>
            </li>
          ))}
        </ul>
        {coverage || list.length > SHORT_ROWS ? (
          <p className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-t border-border pt-3 text-xs text-muted-foreground">
            <span>{coverage}</span>
            {list.length > SHORT_ROWS ? (
              <AppLink href={href({ show: all ? "" : id }, id)} scroll={false} className={linkSmall}>
                {all ? `Show the ${SHORT_ROWS} largest only` : `Show ${formatInt(list.length)} exported items`}
              </AppLink>
            ) : null}
          </p>
        ) : null}
      </>
    );
  };

  const inPair = (point: Changepoint) => Boolean(pair.from && pair.to && point.windowFrom >= pair.from.date && point.windowTo <= pair.to.date);
  const draftsOf = (point: Changepoint): Note[] => decisions.filter((note) => str(note.payload.changepoint) === point.note.id || strList(note.payload.sources).includes(point.note.id));

  const neutral = direction("neutral");
  const tiles = [
    {
      label: "Differences",
      value: formatInt(total),
      hint: exact ? "all measured" : "listed in the export",
      info: "Every measured difference between the two snapshots: module edges, cycles, metrics, endpoints and hotspots. Without full detail in the export, only the exported items are counted.",
    },
    {
      label: "Better / worse",
      value: (
        <>
          <span className="text-success">{formatInt(direction("better"))}</span>
          <span className="font-normal text-faint"> / </span>
          <span className="text-destructive">{formatInt(direction("worse"))}</span>
        </>
      ),
      hint: `${formatInt(neutral)} without direction`,
      info: `The direction is read from the measurement alone, not from a goal.${exactDirections ? "" : " Counted over the exported items."}`,
    },
    {
      label: "Module edges",
      value: `${count("new_usage")} / ${count("edge_removed")}`,
      hint: "new / removed",
      info: `Edges between modules that exist in both snapshots. Besides these, ${count("edge_weight")} edges changed their weight and ${count("edge_targets")} have other imports behind them.`,
    },
    {
      label: "Cycles",
      value: `${count("cycle_added")} / ${count("cycle_removed")}`,
      hint: "grew / shrank",
      info: `Cycles that grew or appeared, and cycles that shrank or went.${count("cycle_merged", "cycle_split") > 0 ? ` Also ${count("cycle_merged")} merged and ${count("cycle_split")} split.` : ""}`,
    },
    {
      label: "Endpoints",
      value: `${formatInt(count("api_added"))} / ${formatInt(count("api_removed"))}`,
      hint: "added / removed",
      info: `Endpoints compared by method and path. Besides these, ${formatInt(count("api_changed"))} moved to another handler or file.`,
    },
    { label: "Hotspots", value: formatInt(count("hotspot_emerging")), hint: "emerging", info: "Files whose hotspot value rose between the two snapshots." },
  ];

  const largest =
    items.length === 0 ? (
      // the export keeps no detail rows for a pair between two quarter snapshots: say what was measured
      <EmptyState title={total > 0 ? `${differenceCount}, without detail in the export` : "No measured differences"} mood={total > 0 ? "sleepy" : "calm"} command="checky run">
        <p>
          {total > 0
            ? "The export holds the counts of this pair and not its single differences. The module graph tab compares the two snapshots when both dependency graphs are in the export."
            : "The module graph tab compares the two snapshots when both dependency graphs are in the export."}
        </p>
      </EmptyState>
    ) : (
      <PageGrid>
        <Panel
          title={items.length > LEAD ? `The ${LEAD} largest differences` : "The differences"}
          description={shownCount(lead.length, total) || undefined}
          info="Ordered by the share of the later system each difference touches."
          id="largest"
          className="scroll-mt-24"
        >
          <ol className="m-0 flex list-none flex-col divide-y divide-border p-0">
            {lead.map((item, position) => (
              <li key={item.note.id} className="grid grid-cols-[1.75rem_minmax(0,1fr)] gap-x-4 gap-y-2 py-4 first:pt-1 last:pb-0 lg:grid-cols-[1.75rem_minmax(0,1fr)_minmax(12rem,16rem)]">
                <RankNumeral rank={position + 1} size="sm" className="w-7 pt-0.5" />
                <div className="flex min-w-0 flex-col items-start gap-2">
                  <NoteLink repo={repo} id={item.note.id} className={cn(titleLink, "text-[15px]")} title="Open the drift item with its trace">
                    {item.sentence}
                  </NoteLink>
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                    <span className="text-xs text-muted-foreground">{TYPE_LABEL[item.type] ?? item.type}</span>
                    {item.direction === "neutral" ? null : <DirectionMark direction={item.direction} />}
                    <Magnitude value={item.magnitude} label="of the system" />
                    {item.modules.length > 0 ? <ModuleList modules={item.modules} max={5} /> : null}
                  </div>
                  {imports(item)}
                  {codeOf(item)}
                  {changeLinks(item)}
                </div>
                {verdicts.has(item.note.id) ? <div className="col-start-2 min-w-0 lg:col-start-3">{verdictOf(item, false)}</div> : null}
              </li>
            ))}
          </ol>
        </Panel>
        {/* A side with nothing in it is left out; the one that remains takes the full row. */}
        {direction("better") > 0 ? (
          <Panel
            title="Improvements"
            description={`${formatInt(direction("better"))} got better`}
            info="Direction better, read from the measurement alone."
            span={direction("worse") > 0 ? 6 : 12}
            id="better"
            className="scroll-mt-24"
          >
            {shortList(better, "better", "No measurement got better in this pair.")}
          </Panel>
        ) : null}
        {direction("worse") > 0 ? (
          <Panel
            title="Regressions"
            description={`${formatInt(direction("worse"))} got worse`}
            info="Direction worse, read from the measurement alone."
            span={direction("better") > 0 ? 6 : 12}
            id="worse"
            className="scroll-mt-24"
          >
            {shortList(worse, "worse", "No measurement got worse in this pair.")}
          </Panel>
        ) : null}
      </PageGrid>
    );

  const graphTab = (
    <Suspense fallback={<p className="text-[13px] text-muted-foreground">Loading the graph</p>}>
      <DiffGraph repo={repo} pair={pair.label} scope={scope} scopeParam="graph" />
    </Suspense>
  );

  const timeTab = (
    <PageGrid>
      <Panel
        title="Repo metrics"
        description="At every snapshot, quarterly ones included"
        info="One small chart per metric on a shared time axis. Bands mark changepoints: steps in which the module graph changed more than in the other steps. Dashed lines mark the two snapshots of this pair."
        id="time"
      >
        <OverTime repo={repo} series={trend} changepoints={points} pair={pair} />
      </Panel>
      <Panel
        title="Changepoints"
        description={points.length === 0 ? "None stands out" : `${points.length} ${points.length === 1 ? "step stands" : "steps stand"} out`}
        info="A changepoint is a step between two neighbouring snapshots whose module graph changed much more than the median step."
        id="changepoints"
      >
        {points.length === 0 ? (
          <p className="text-[13px] text-muted-foreground">No step between two neighbouring snapshots stands out from the others.</p>
        ) : (
          <ol className="m-0 grid list-none grid-cols-[repeat(auto-fit,minmax(min(100%,26rem),1fr))] gap-x-8 gap-y-5 p-0">
            {points.map((point) => {
              const drafts = draftsOf(point);
              const largestNotes = point.items.map((id) => index.get(id)).filter((note): note is Note => note !== undefined);
              return (
                <li key={point.note.id} className="grid grid-cols-1 gap-3 md:grid-cols-[7.5rem_minmax(0,1fr)] md:gap-4">
                  <div className="flex flex-col gap-0.5 self-start border-l-[3px] border-warning-strong pl-2.5 text-xs">
                    <span className="font-mono text-foreground">
                      {point.labelFrom} to {point.labelTo}
                    </span>
                    <span className="text-muted-foreground tabular-nums">{formatDate(point.windowFrom)}</span>
                    <span className="text-muted-foreground tabular-nums">{formatDate(point.windowTo)}</span>
                    <span className="text-faint">{inPair(point) ? "inside this pair" : "outside this pair"}</span>
                  </div>
                  <div className="flex min-w-0 flex-col items-start gap-1.5">
                    <NoteLink repo={repo} id={point.note.id} className={titleLink} title="Open the changepoint with its trace">
                      {formatInt(point.itemCount)} {point.itemCount === 1 ? "difference" : "differences"} in the module graph
                      {point.median !== null && point.median > 0 ? `, ${(point.score / point.median).toFixed(1)} times the median step` : ""}
                    </NoteLink>
                    <span className={measureClass}>
                      score {point.score.toFixed(2)} per quarter
                      {point.median !== null ? `, median ${point.median.toFixed(2)} over ${point.steps ?? "?"} steps` : ", too few steps for a median"}
                    </span>
                    {point.modules.length > 0 ? <ModuleList modules={point.modules} max={8} /> : null}
                    <ul className="m-0 flex w-full list-none flex-col gap-0.5 p-0 text-[13px]">
                      {largestNotes.slice(0, 4).map((note) => (
                        <li key={note.id}>
                          <NoteLink repo={repo} id={note.id} title={note.summary}>
                            {toItem(note).title}
                          </NoteLink>
                        </li>
                      ))}
                      {point.itemCount > Math.min(4, largestNotes.length) ? <li className="text-xs text-faint">{shownCount(Math.min(4, largestNotes.length), point.itemCount)}</li> : null}
                    </ul>
                    {drafts.map((draft) => (
                      <span key={draft.id} className="inline-flex flex-wrap items-baseline gap-x-2 gap-y-1 text-[13px]">
                        <Chip tone="llm" title="A reasoned guess written from the history, not confirmed by a human">
                          draft decision
                        </Chip>
                        <AppLink href={`/${repo}/adrs#adr-${draft.id}`}>{str(draft.payload.title, draft.summary)}</AppLink>
                      </span>
                    ))}
                  </div>
                </li>
              );
            })}
          </ol>
        )}
      </Panel>
    </PageGrid>
  );

  const groups: ChangeGroup[] = DRIFT_GROUPS.flatMap((group) => {
    const all = items.filter((item) => group.types.includes(item.type));
    const groupTotal = count(...group.types);
    if (groupTotal === 0) return [];
    const expanded = open === group.id;
    const rows = expanded ? all : all.slice(0, GROUP_ROWS);
    const groupWorse = all.filter((item) => item.direction === "worse").length;
    const groupBetter = all.filter((item) => item.direction === "better").length;
    const coverage = shownCount(rows.length, groupTotal);
    return [
      {
        id: group.id,
        title: group.title,
        summary: (
          <>
            {groupWorse > 0 ? <ToneBadge tone="red">{groupWorse} worse</ToneBadge> : null}
            {groupBetter > 0 ? <ToneBadge tone="green">{groupBetter} better</ToneBadge> : null}
            <span className="min-w-8 text-right text-muted-foreground tabular-nums">{formatInt(groupTotal)}</span>
          </>
        ),
        content: (
          <>
            <DataTable columns={columns} rows={rows} rowKey={(item) => item.note.id} className="min-w-[940px] table-fixed" />
            {coverage || all.length > GROUP_ROWS ? (
              <p className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-5 pt-3 text-xs text-muted-foreground">
                <span>{coverage}</span>
                {all.length > GROUP_ROWS ? (
                  <AppLink href={href({ show: expanded ? "" : group.id }, group.id)} scroll={false} className={linkSmall}>
                    {expanded ? `Show the ${GROUP_ROWS} largest only` : `Show ${formatInt(all.length)} exported items`}
                  </AppLink>
                ) : null}
              </p>
            ) : null}
          </>
        ),
      },
    ];
  });

  const hasApi = apiItems.length > 0 || apiTotal > 0 || Boolean(surfaceBefore || surfaceAfter || unresolved);
  const apiTab = (
    <Panel
      title="API surface"
      description={
        surfaceBefore && surfaceAfter
          ? `${formatInt(num(surfaceBefore.payload.endpoints) ?? 0)} endpoints at ${pair.fromLabel}, ${formatInt(num(surfaceAfter.payload.endpoints) ?? 0)} at ${pair.toLabel}`
          : "Endpoints added, removed and moved"
      }
      info="Endpoints are compared by method and path. A renamed path counts as one removed and one added endpoint."
      id="api"
      flush
    >
      {apiItems.length === 0 ? (
        <p className="px-5 pb-4 text-[13px] text-muted-foreground">
          {apiCoverage ||
            (surfaceBefore && surfaceAfter
              ? "No endpoints with resolved paths were added, removed or moved in this pair."
              : "The export holds no list of endpoints for both snapshots, so endpoints are not compared.")}
        </p>
      ) : (
        <>
          <DataTable
            columns={apiModuleColumns}
            rows={apiModuleRows}
            rowKey={(row) => row.module}
            className="table-fixed"
            caption={`${formatInt(apiTotal)} ${exact ? "endpoint differences" : "exported endpoint differences"} by module.${apiCoverage ? ` ${apiCoverage}. Module counts use the exported endpoints.` : ""}`}
          />
          {apiModules.length > API_MODULES ? (
            <p className="border-t border-border px-5 py-2.5 text-xs text-muted-foreground">
              {apiModuleCoverage ? <span>Exported modules: {apiModuleCoverage}. </span> : null}
              <AppLink href={href({ show: open === "api" ? "" : "api" }, "api")} scroll={false} className={linkSmall}>
                {open === "api" ? `Show the ${API_MODULES} modules with the most differences only` : `Show all ${apiModules.length} modules`}
              </AppLink>
            </p>
          ) : null}
          {apiModule ? (
            <div id="api-endpoints" className="scroll-mt-24 border-t border-border">
              <h3 className="flex items-baseline gap-2 px-5 pt-4 pb-1 text-[15px] font-semibold">
                {apiCoverage || !exact ? "Exported endpoints of" : "Endpoints of"} <span className="font-mono text-[13px]">{apiModule}</span>
                <span className="text-xs font-normal text-faint tabular-nums">{apiRows.length}</span>
              </h3>
              <DataTable columns={apiColumns} rows={apiRows} rowKey={(item) => item.note.id} empty={`No endpoint of ${apiModule} differs in this pair.`} />
            </div>
          ) : null}
        </>
      )}
      {unresolved ? (
        <p className="border-t border-border px-5 py-3 text-[13px] text-muted-foreground">
          Not compared: {formatInt(num(unresolved.measures.count_before) ?? 0)} endpoint entries at {pair.fromLabel} and {formatInt(num(unresolved.measures.count_after) ?? 0)} at{" "}
          {pair.toLabel} have a path that could not be resolved. <NoteLink repo={repo} id={unresolved.note.id}>Open the note</NoteLink>
        </p>
      ) : null}
      {surfaceBefore || surfaceAfter ? (
        <p className="flex flex-wrap gap-x-4 gap-y-1 border-t border-border px-5 py-3 text-xs">
          <span className="text-faint">Compared:</span>
          {surfaceBefore ? (
            <NoteLink repo={repo} id={surfaceBefore.id}>
              endpoints at {pair.fromLabel}
            </NoteLink>
          ) : null}
          {surfaceAfter ? (
            <NoteLink repo={repo} id={surfaceAfter.id}>
              endpoints at {pair.toLabel}
            </NoteLink>
          ) : null}
        </p>
      ) : null}
    </Panel>
  );

  const tabs: HashTab[] = [
    { value: "largest", label: "Largest changes", content: largest },
    // The canvas lays itself out on mount and fits to its container, so it mounts only once its tab is shown
    { value: "graph", label: "Module graph", content: graphTab, lazy: true },
    { value: "over-time", label: "Over time", count: points.length > 0 ? points.length : undefined, content: timeTab },
    ...(groups.length > 0 ? [{ value: "all", label: "All changes", count: formatInt(total), content: <ChangeGroups groups={groups} defaultOpen={groups.some((group) => group.id === open) ? open : undefined} /> }] : []),
    ...(hasApi ? [{ value: "api-surface", label: "API surface", count: apiTotal > 0 ? formatInt(apiTotal) : undefined, content: apiTab }] : []),
    ...((manifest?.kinds["cohort.report"] ?? 0) > 0 ? [{ value: "change-habits", label: "Change habits", content: <ChangeHabits repo={repo} /> }] : []),
  ];
  // The search params that expand something also pick the tab that holds it.
  const wanted = apiModule || open === "api" ? "api-surface" : groups.some((group) => group.id === open) ? "all" : scope ? "graph" : "largest";
  const defaultTab = tabs.some((tab) => tab.value === wanted) ? wanted : "largest";

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Drift"
        description={`What changed from ${pair.fromLabel} to ${pair.toLabel}`}
        meta={
          <>
            <span>
              <span className="font-mono">{pair.fromLabel}</span> <span className="font-mono">{shortCommit(pair.fromCommit)}</span> · {formatDate(pair.from?.date)}
            </span>
            <span>
              <span className="font-mono">{pair.toLabel}</span> <span className="font-mono">{shortCommit(pair.toCommit)}</span> · {formatDate(pair.to?.date)}
            </span>
          </>
        }
        actions={
          pairs.length > 1 ? (
            <Segmented
              label="Pair"
              options={pairs.map((entry) => ({
                label: entry.label,
                href: `/${repo}/drift?pair=${encodeURIComponent(entry.label)}`,
                active: entry.label === pair.label,
                title: `${entry.fromLabel} to ${entry.toLabel}`,
              }))}
            />
          ) : null
        }
      />

      <Tiles items={tiles} className="grid-cols-2 sm:grid-cols-3 xl:grid-cols-6" />

      <HashTabs label="Drift views" defaultValue={defaultTab} tabs={tabs} />
      <Suspense fallback={null}>
        <FollowHash />
      </Suspense>
    </div>
  );
}
