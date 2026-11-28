import type { Metadata } from "next";
import { Suspense, type ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { DataTable, type Column } from "@/components/DataTable";
import { DirectionMark, LocationList, Magnitude, ModuleList } from "@/components/DriftMarks";
import { EmptyState } from "@/components/EmptyState";
import { NoteLink } from "@/components/NoteLink";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { Segmented } from "@/components/Segmented";
import { Tiles } from "@/components/Tiles";
import { VerdictCell } from "@/components/VerdictCell";
import { DiffGraph } from "@/components/views/DiffGraph";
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

import { OverTime } from "./OverTime";
import styles from "./page.module.css";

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
  api_added: { label: "added", tone: "bonus" },
  api_removed: { label: "removed", tone: "neutral" },
  api_changed: { label: "moved", tone: "det" },
} as const;

interface ApiModule {
  module: string;
  added: number;
  removed: number;
  moved: number;
}

export default async function DriftPage(props: PageProps<"/[repo]/drift">) {
  const [{ repo }, searchParams] = await Promise.all([props.params, props.searchParams]);
  const [manifest, pairs] = await Promise.all([getManifest(repo), listPairs(repo)]);
  const name = manifest?.display_name ?? repo;
  const pair = pickPair(pairs, single(searchParams.pair));

  if (!pair) {
    return (
      <div className="stack">
        <PageHeader eyebrow="Drift" title={name} />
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
      <ul className={styles.changes} aria-label="Changes merged between the two snapshots in the modules of this item">
        {changes.slice(0, 2).map((change) => {
          const url = pullRequestUrl(github, change);
          return (
            <li key={change.id}>
              <NoteLink repo={repo} id={change.id} className={styles.change} title="Open the change note with its trace">
                {sourceLabel(change)}
              </NoteLink>
              <span className={styles.changeTitle}>{sourceTitle(change)}</span>
              {url ? (
                <a href={url} target="_blank" rel="noreferrer" className={styles.external}>
                  on GitHub
                </a>
              ) : null}
            </li>
          );
        })}
        {changes.length > 2 ? <li className="faint">and {changes.length - 2} more linked changes, listed with the verdict</li> : null}
      </ul>
    );
  };

  /** What an edge_targets item is about: which imports came and which went. */
  const imports = (item: DriftItem): ReactNode => {
    if (item.type !== "edge_targets") return null;
    const added = recList(item.measures.added);
    const removed = recList(item.measures.removed);
    const more = (shown: number, total: number | null) => (total !== null && total > shown ? <span className="faint">and {formatInt(total - shown)} more</span> : null);
    return (
      <dl className={styles.imports}>
        {added.length > 0 ? (
          <div>
            <dt>now imports</dt>
            <dd>
              {added.slice(0, 2).map((entry) => (
                <span key={`${str(entry.src_file)}>${str(entry.dst_file)}`} className="mono" title={`${str(entry.src_file)} imports ${str(entry.dst_file)}`}>
                  {tail(str(entry.dst_file), 3)}
                </span>
              ))}
              {more(Math.min(2, added.length), num(item.measures.added_count))}
            </dd>
          </div>
        ) : null}
        {removed.length > 0 ? (
          <div>
            <dt>no longer imports</dt>
            <dd>
              {removed.slice(0, 2).map((entry) => (
                <span key={`${str(entry.src_file)}>${str(entry.dst_file)}`} className="mono" title={`${str(entry.src_file)} imported ${str(entry.dst_file)}`}>
                  {tail(str(entry.dst_file), 3)}
                </span>
              ))}
              {more(Math.min(2, removed.length), num(item.measures.removed_count))}
            </dd>
          </div>
        ) : null}
      </dl>
    );
  };

  const codeOf = (item: DriftItem): ReactNode => {
    const lines = leadCode.get(item.note.id) ?? [];
    if (lines.length === 0) return item.locations.length > 0 ? <LocationList locations={item.locations} github={github} commit={commitOf(item)} max={2} /> : null;
    return (
      <ul className={styles.code}>
        {lines.slice(0, 2).map((line) => (
          <li key={line.id}>
            <span className={styles.codeWhere}>
              {line.url ? (
                <a href={line.url} target="_blank" rel="noreferrer" title={`${line.path}: open the line on GitHub`}>
                  {tail(line.path, 1)} {lineRange(line.start, line.end)}
                </a>
              ) : (
                <span>
                  {tail(line.path, 1)} {lineRange(line.start, line.end)}
                </span>
              )}
              <NoteLink repo={repo} id={line.id} className={styles.spanNote} title="Open the code.span note with its trace">
                note
              </NoteLink>
            </span>
            <code className={styles.codeLine}>{line.text.split("\n")[0]?.trim()}</code>
          </li>
        ))}
        {lines.length > 2 ? <li className="faint">and {lines.length - 2} more lines in the note of this item</li> : null}
      </ul>
    );
  };

  const columns: Column<DriftItem>[] = [
    {
      id: "title",
      header: "Change",
      cell: (item) => (
        <span className={styles.titleCell}>
          <NoteLink repo={repo} id={item.note.id} className={styles.title} title={item.note.summary}>
            {item.title}
          </NoteLink>
          {measureLine(item) ? <span className={styles.measure}>{measureLine(item)}</span> : null}
        </span>
      ),
    },
    { id: "direction", header: "Direction", nowrap: true, cell: (item) => <DirectionMark direction={item.direction} /> },
    { id: "magnitude", header: "Share", nowrap: true, cell: (item) => <Magnitude value={item.magnitude} /> },
    { id: "modules", header: "Modules", cell: (item) => <ModuleList modules={item.modules} max={4} /> },
    { id: "verdict", header: "Verdict", cell: (item) => <VerdictCell repo={repo} verdict={verdicts.get(item.note.id)} notes={index} compact /> },
    { id: "code", header: "Code", cell: (item) => <LocationList locations={item.locations} github={github} commit={commitOf(item)} max={1} /> },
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

  const apiModuleColumns: Column<ApiModule>[] = [
    { id: "module", header: "Module", cell: (row) => <span className="mono">{row.module}</span> },
    { id: "added", header: "Added", numeric: true, cell: (row) => (row.added ? formatInt(row.added) : <span className="faint">0</span>) },
    { id: "removed", header: "Removed", numeric: true, cell: (row) => (row.removed ? formatInt(row.removed) : <span className="faint">0</span>) },
    { id: "moved", header: "Moved", numeric: true, cell: (row) => (row.moved ? formatInt(row.moved) : <span className="faint">0</span>) },
    {
      id: "open",
      header: "Endpoints",
      cell: (row) =>
        row.module === apiModule ? (
          <AppLink href={href({ api: "" }, "api")} scroll={false} className={styles.toggle}>
            Hide
          </AppLink>
        ) : (
          <AppLink href={href({ api: row.module }, "api-endpoints")} className={styles.toggle}>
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
      cell: (item) => {
        const change = API_CHANGE[item.type as keyof typeof API_CHANGE];
        return <Chip tone={change.tone}>{change.label}</Chip>;
      },
    },
    {
      id: "endpoint",
      header: "Endpoint",
      cell: (item) => (
        <NoteLink repo={repo} id={item.note.id} className={styles.endpoint}>
          <b>{str(item.measures.method)}</b> {str(item.measures.path) || item.title}
        </NoteLink>
      ),
    },
    {
      id: "handler",
      header: "Handler",
      cell: (item) => {
        const before = str(item.measures.handler_before);
        return (
          <span className={styles.titleCell}>
            <span className="mono">{str(item.measures.handler) || "unknown"}</span>
            {before ? <span className={styles.measure}>before: {before} in {tail(str(item.measures.file_before), 1)}</span> : null}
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
    if (measured === 0) return <p className="muted">{empty}</p>;
    const all = open === id;
    const rows = all ? list : list.slice(0, SHORT_ROWS);
    const coverage = shownCount(rows.length, measured);
    return (
      <>
        <ul className={styles.shortList}>
          {rows.map((item) => (
            <li key={item.note.id}>
              <span className={styles.shortMain}>
                <NoteLink repo={repo} id={item.note.id} className={styles.title} title={item.note.summary}>
                  {item.title}
                </NoteLink>
                <span className={styles.measure}>{measureLine(item)}</span>
              </span>
              <span className={styles.shortFacts}>
                <Magnitude value={item.magnitude} />
                <VerdictCell repo={repo} verdict={verdicts.get(item.note.id)} notes={index} compact />
              </span>
            </li>
          ))}
        </ul>
        {coverage ? <p className={styles.measure}>{coverage}</p> : null}
        {list.length > SHORT_ROWS ? (
          <AppLink href={href({ show: all ? "" : id }, id)} scroll={false} className={styles.toggle}>
            {all ? `Show the ${SHORT_ROWS} largest only` : `Show ${formatInt(list.length)} exported items`}
          </AppLink>
        ) : null}
      </>
    );
  };

  const inPair = (point: Changepoint) => Boolean(pair.from && pair.to && point.windowFrom >= pair.from.date && point.windowTo <= pair.to.date);
  const draftsOf = (point: Changepoint): Note[] => decisions.filter((note) => str(note.payload.changepoint) === point.note.id || strList(note.payload.sources).includes(point.note.id));

  return (
    <div className="stack">
      <PageHeader
        eyebrow="Drift"
        title={`What changed from ${pair.fromLabel} to ${pair.toLabel}`}
        meta={
          <>
            <span>
              {pair.fromLabel} {shortCommit(pair.fromCommit)} {formatDate(pair.from?.date)}
            </span>
            <span>
              {pair.toLabel} {shortCommit(pair.toCommit)} {formatDate(pair.to?.date)}
            </span>
            <span>
              {differenceCount}
            </span>
          </>
        }
      >
        {pairs.length > 1 ? (
          <Segmented
            label="Pair"
            options={pairs.map((entry) => ({
              label: entry.label,
              href: `/${repo}/drift?pair=${encodeURIComponent(entry.label)}`,
              active: entry.label === pair.label,
              title: `${entry.fromLabel} to ${entry.toLabel}`,
            }))}
          />
        ) : null}
      </PageHeader>

      <div className="grid">
        {items.length === 0 ? (
          <div className={styles.full}>
            {/* the export keeps no detail rows for a pair between two quarter snapshots: say what was measured */}
            <EmptyState title={total > 0 ? `${differenceCount}, without detail in the export` : "No measured differences"} mood={total > 0 ? "sleepy" : "calm"} command="checky run">
              <p>
                {total > 0
                  ? "The export holds the counts of this pair and not its single differences. The graph below compares the two snapshots when both dependency graphs are in the export."
                  : "The graph below compares the two snapshots when both dependency graphs are in the export."}
              </p>
            </EmptyState>
          </div>
        ) : (
          <Panel
            title={items.length > LEAD ? `The ${LEAD} largest differences` : "The differences"}
            tag={shownCount(lead.length, total) || "by the share of the later system each one touches"}
            id="largest"
          >
            <ol className={styles.lead}>
              {lead.map((item, position) => (
                <li key={item.note.id} className={styles.leadItem}>
                  <span className={styles.rank}>{position + 1}</span>
                  <div className={styles.leadMain}>
                    <NoteLink repo={repo} id={item.note.id} className={styles.sentence} title="Open the drift item with its trace">
                      {item.sentence}
                    </NoteLink>
                    <div className={styles.leadFacts}>
                      <Chip>{TYPE_LABEL[item.type] ?? item.type}</Chip>
                      {item.direction === "neutral" ? null : <DirectionMark direction={item.direction} />}
                      <Magnitude value={item.magnitude} />
                      {item.modules.length > 0 ? <ModuleList modules={item.modules} max={5} /> : null}
                    </div>
                    {imports(item)}
                    {codeOf(item)}
                    {changeLinks(item)}
                  </div>
                  <div className={styles.leadVerdict}>
                    <VerdictCell repo={repo} verdict={verdicts.get(item.note.id)} notes={index} />
                  </div>
                </li>
              ))}
            </ol>
          </Panel>
        )}

        <div className={styles.full}>
          <Tiles
            items={[
              { label: "Module edges", value: `${count("new_usage")} / ${count("edge_removed")}`, hint: "new / removed, between modules of both snapshots" },
              { label: "Edges that changed", value: `${count("edge_weight")} / ${count("edge_targets")}`, hint: "weight changed / other imports behind the edge" },
              {
                label: "Cycles",
                value: `${count("cycle_added")} / ${count("cycle_removed")}`,
                hint: `grew or appeared / shrank or went${count("cycle_merged", "cycle_split") > 0 ? `, ${count("cycle_merged")} merged, ${count("cycle_split")} split` : ""}`,
              },
              { label: "Endpoints", value: `${formatInt(count("api_added"))} / ${formatInt(count("api_removed"))}`, hint: `added / removed, ${count("api_changed")} moved` },
              { label: "Emerging hotspots", value: formatInt(count("hotspot_emerging")), hint: "files with a rising hotspot value" },
              { label: "Better / worse", value: `${formatInt(direction("better"))} / ${formatInt(direction("worse"))}`, hint: `${formatInt(direction("neutral"))} without a direction${exactDirections ? "" : " in the export"}` },
            ]}
          />
        </div>

        <Panel title="Module graph" tag={`${pair.toLabel} compared with ${pair.fromLabel}, select an edge to see its drift item`} id="graph">
          <Suspense fallback={<p className="muted">Loading the graph</p>}>
            <DiffGraph repo={repo} pair={pair.label} scope={scope} scopeParam="graph" />
          </Suspense>
        </Panel>

        <Panel title="Over time" tag="repo metrics at every snapshot, quarterly ones included" id="time">
          <OverTime repo={repo} series={trend} changepoints={points} pair={pair} />
          <div className={styles.pointsBlock}>
            <h3 className={styles.subhead}>
              Changepoints <span>{points.length}</span>
            </h3>
            {points.length === 0 ? (
              <p className="muted">No step between two neighbouring snapshots stands out from the others.</p>
            ) : (
              <ol className={styles.points}>
                {points.map((point) => {
                  const drafts = draftsOf(point);
                  const largest = point.items.map((id) => index.get(id)).filter((note): note is Note => note !== undefined);
                  return (
                    <li key={point.note.id} className={styles.point}>
                      <div className={styles.window}>
                        <span className="mono">
                          {point.labelFrom} to {point.labelTo}
                        </span>
                        <span className="num">{formatDate(point.windowFrom)}</span>
                        <span className="num">{formatDate(point.windowTo)}</span>
                        <span className="faint">{inPair(point) ? "inside this pair" : "outside this pair"}</span>
                      </div>
                      <div className={styles.pointBody}>
                        <NoteLink repo={repo} id={point.note.id} className={styles.title} title="Open the changepoint with its trace">
                          {formatInt(point.itemCount)} {point.itemCount === 1 ? "difference" : "differences"} in the module graph
                          {point.median !== null && point.median > 0 ? `, ${(point.score / point.median).toFixed(1)} times the median step` : ""}
                        </NoteLink>
                        <span className={styles.measure}>
                          score {point.score.toFixed(2)} per quarter
                          {point.median !== null ? `, median ${point.median.toFixed(2)} over ${point.steps ?? "?"} steps` : ", too few steps for a median"}
                        </span>
                        {point.modules.length > 0 ? <ModuleList modules={point.modules} max={8} /> : null}
                        <ul className={styles.pointItems}>
                          {largest.slice(0, 4).map((note) => (
                            <li key={note.id}>
                              <NoteLink repo={repo} id={note.id} title={note.summary}>
                                {toItem(note).title}
                              </NoteLink>
                            </li>
                          ))}
                          {point.itemCount > Math.min(4, largest.length) ? (
                            <li className="faint">{shownCount(Math.min(4, largest.length), point.itemCount)}</li>
                          ) : null}
                        </ul>
                        {drafts.map((draft) => (
                          <span key={draft.id} className={styles.draft}>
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
          </div>
        </Panel>

        {items.length > 0 ? (
          <>
            <Panel title="Improvements" tag="direction better, read from the measurement alone" span={6} id="better">
              {shortList(better, "better", "No measurement got better in this pair.")}
            </Panel>
            <Panel title="Regressions" tag="direction worse, read from the measurement alone" span={6} id="worse">
              {shortList(worse, "worse", "No measurement got worse in this pair.")}
            </Panel>

            {DRIFT_GROUPS.map((group) => {
              const all = items.filter((item) => group.types.includes(item.type));
              const groupTotal = count(...group.types);
              if (groupTotal === 0) return null;
              const expanded = open === group.id;
              const rows = expanded ? all : all.slice(0, GROUP_ROWS);
              return (
                <Panel
                  key={group.id}
                  title={group.title}
                  tag={shownCount(rows.length, groupTotal) || `${formatInt(groupTotal)} ${groupTotal === 1 ? "item" : "items"}, largest first`}
                  id={group.id}
                  flush
                  actions={
                    all.length > GROUP_ROWS ? (
                      <AppLink href={href({ show: expanded ? "" : group.id }, group.id)} scroll={false} className={styles.toggle}>
                        {expanded ? `Show the ${GROUP_ROWS} largest only` : `Show ${formatInt(all.length)} exported items`}
                      </AppLink>
                    ) : null
                  }
                >
                  <div className={styles.items}>
                    <DataTable columns={columns} rows={rows} rowKey={(item) => item.note.id} />
                  </div>
                </Panel>
              );
            })}
          </>
        ) : null}

        <Panel
          title="API surface"
          tag={
            surfaceBefore && surfaceAfter
              ? `${formatInt(num(surfaceBefore.payload.endpoints) ?? 0)} endpoints at ${pair.fromLabel}, ${formatInt(num(surfaceAfter.payload.endpoints) ?? 0)} at ${pair.toLabel}`
              : "endpoints added, removed and moved"
          }
          id="api"
          flush
        >
          {apiItems.length === 0 ? (
            <p className={styles.note}>
              {apiCoverage || (surfaceBefore && surfaceAfter
                ? "No endpoints with resolved paths were added, removed or moved in this pair."
                : "The export holds no list of endpoints for both snapshots, so endpoints are not compared.")}
            </p>
          ) : (
            <>
              <div className={styles.apiModules}>
                <DataTable
                  columns={apiModuleColumns}
                  rows={apiModuleRows}
                  rowKey={(row) => row.module}
                  caption={`${formatInt(apiTotal)} ${exact ? "endpoint differences" : "exported endpoint differences"} by method and path. ${apiCoverage ? `${apiCoverage}. Module counts use the exported endpoints. ` : ""}A renamed path counts as one removed and one added endpoint.`}
                />
              </div>
              {apiModules.length > API_MODULES ? (
                <p className={styles.more}>
                  {apiModuleCoverage ? <span className={styles.measure}>Exported modules: {apiModuleCoverage}. </span> : null}
                  <AppLink href={href({ show: open === "api" ? "" : "api" }, "api")} scroll={false} className={styles.toggle}>
                    {open === "api" ? `Show the ${API_MODULES} modules with the most differences only` : `Show all ${apiModules.length} modules`}
                  </AppLink>
                </p>
              ) : null}
              {apiModule ? (
                <div id="api-endpoints" className={styles.apiEndpoints}>
                  <h3 className={styles.subhead}>
                    {apiCoverage || !exact ? "Exported endpoints of" : "Endpoints of"} <span className="mono">{apiModule}</span> <span>{apiRows.length}</span>
                  </h3>
                  <DataTable columns={apiColumns} rows={apiRows} rowKey={(item) => item.note.id} empty={`No endpoint of ${apiModule} differs in this pair.`} />
                </div>
              ) : null}
            </>
          )}
          {unresolved ? (
            <p className={styles.note}>
              Not compared: {formatInt(num(unresolved.measures.count_before) ?? 0)} endpoint entries at {pair.fromLabel} and{" "}
              {formatInt(num(unresolved.measures.count_after) ?? 0)} at {pair.toLabel} have a path that could not be resolved.{" "}
              <NoteLink repo={repo} id={unresolved.note.id}>Open the note</NoteLink>
            </p>
          ) : null}
          {surfaceBefore || surfaceAfter ? (
            <p className={styles.surfaces}>
              <span className="faint">Compared:</span>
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
      </div>
    </div>
  );
}
