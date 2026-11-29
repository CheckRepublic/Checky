import { AppLink } from "@/components/AppLink";
import { DataTable, type Column } from "@/components/DataTable";
import { LocationList } from "@/components/DriftMarks";
import { NoteLink } from "@/components/NoteLink";
import { Panel } from "@/components/Panel";
import { subTitle } from "@/components/type";
import type { ApiTrend as Trend } from "@/lib/apiModules";
import { API_TYPES, shownCount, type DriftItem, type PairInfo } from "@/lib/drift";
import { formatInt } from "@/lib/format";
import { num, str } from "@/lib/payload";
import type { Note } from "@/lib/types";
import { cn } from "@/lib/utils";

import { ApiTrend } from "./ApiTrend";
import { commitOf, driftHref, linkSmall, measureClass, tail, type DriftState } from "./shared";

/** Modules in the table of endpoints before the reader asks for all. */
const API_MODULES = 10;
const NO_MODULE = "(no module)";

const API_CHANGE = {
  api_added: "added",
  api_removed: "removed",
  api_path_changed: "path changed",
  api_changed: "moved",
} as const;

interface ApiModule {
  module: string;
  added: number;
  removed: number;
  pathChanged: number;
  moved: number;
}

const differences = (row: ApiModule) => row.added + row.removed + row.pathChanged + row.moved;

interface ApiSurfaceProps {
  state: DriftState;
  pair: PairInfo;
  github?: string;
  /** Exported endpoint items of the pair. */
  items: readonly DriftItem[];
  /** All endpoint differences, also the ones without detail in the export. */
  total: number;
  exact: boolean;
  /** The note about endpoints whose path could not be resolved, if any. */
  unresolved: DriftItem | null;
  surfaceBefore?: Note;
  surfaceAfter?: Note;
  /** Endpoint counts at every key snapshot with a list of endpoints. */
  trend?: Trend;
}

/** Endpoints added, removed, with another path and moved between the two snapshots, by module and then one by one. */
export function ApiSurface({ state, pair, github, items, total, exact, unresolved, surfaceBefore, surfaceAfter, trend }: ApiSurfaceProps) {
  const { repo, show: open, api: apiModule } = state;
  const coverage = shownCount(items.length, total);
  const moduleOf = (item: DriftItem) => item.modules[0] ?? NO_MODULE;
  const byModule = new Map<string, ApiModule>();
  for (const item of items) {
    const key = moduleOf(item);
    let entry = byModule.get(key);
    if (!entry) {
      entry = { module: key, added: 0, removed: 0, pathChanged: 0, moved: 0 };
      byModule.set(key, entry);
    }
    if (item.type === "api_added") entry.added++;
    else if (item.type === "api_removed") entry.removed++;
    else if (item.type === "api_path_changed") entry.pathChanged++;
    else entry.moved++;
  }
  const modules = [...byModule.values()].sort((a, b) => differences(b) - differences(a) || a.module.localeCompare(b.module));
  const moduleRows = open === "api" ? modules : modules.slice(0, API_MODULES);
  const moduleCoverage = shownCount(moduleRows.length, modules.length);
  const rows = items
    .filter((item) => moduleOf(item) === apiModule)
    .sort((a, b) => API_TYPES.indexOf(a.type) - API_TYPES.indexOf(b.type) || str(a.measures.path).localeCompare(str(b.measures.path)) || a.note.id.localeCompare(b.note.id));

  const zero = <span className="text-faint">0</span>;
  const moduleColumns: Column<ApiModule>[] = [
    { id: "module", header: "Module", headerClassName: "w-[34%]", cell: (row) => <span className="font-mono text-xs">{row.module}</span> },
    { id: "added", header: "Added", numeric: true, cell: (row) => (row.added ? formatInt(row.added) : zero) },
    { id: "removed", header: "Removed", numeric: true, cell: (row) => (row.removed ? formatInt(row.removed) : zero) },
    { id: "pathChanged", header: "Path changed", numeric: true, cell: (row) => (row.pathChanged ? formatInt(row.pathChanged) : zero) },
    { id: "moved", header: "Moved", numeric: true, cell: (row) => (row.moved ? formatInt(row.moved) : zero) },
    {
      id: "open",
      header: "Endpoints",
      cell: (row) =>
        row.module === apiModule ? (
          <AppLink href={driftHref(state, { api: "" }, "api")} scroll={false} className={linkSmall}>
            Hide
          </AppLink>
        ) : (
          <AppLink href={driftHref(state, { api: row.module }, "api-endpoints")} className={linkSmall}>
            Show {formatInt(differences(row))}
          </AppLink>
        ),
    },
  ];

  const columns: Column<DriftItem>[] = [
    {
      id: "change",
      header: "Change",
      nowrap: true,
      cell: (item) => <span className="text-muted-foreground">{API_CHANGE[item.type as keyof typeof API_CHANGE]}</span>,
    },
    {
      id: "endpoint",
      header: "Endpoint",
      cell: (item) => {
        const before = str(item.measures.path_before);
        return (
          <span className="flex min-w-0 flex-col items-start gap-0.5">
            <NoteLink repo={repo} id={item.note.id} className="font-mono text-xs [overflow-wrap:anywhere]">
              <b className="font-semibold">{str(item.measures.method)}</b> {str(item.measures.path) || item.title}
            </NoteLink>
            {before ? <span className={`${measureClass} [overflow-wrap:anywhere]`}>before: {before}</span> : null}
          </span>
        );
      },
    },
    {
      id: "handler",
      header: "Handler",
      cell: (item) => {
        const before = str(item.measures.handler_before);
        // an endpoint with another path keeps its handler: only the file can differ, when the class moved
        const fileBefore = str(item.measures.file_before);
        const movedFile = !before && fileBefore && fileBefore !== str(item.measures.file);
        return (
          <span className="flex min-w-0 flex-col items-start gap-0.5">
            <span className="font-mono text-xs">{str(item.measures.handler) || "unknown"}</span>
            {before ? <span className={measureClass}>before: {before} in {tail(fileBefore, 1)}</span> : null}
            {movedFile ? <span className={measureClass}>before in {tail(fileBefore, 3)}</span> : null}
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
        return <LocationList locations={places.map((place) => ({ ...place, role: "" }))} github={github} commit={commitOf(item, pair)} max={1} />;
      },
    },
  ];

  return (
    <Panel
      title="API surface"
      description={
        surfaceBefore && surfaceAfter
          ? `${formatInt(num(surfaceBefore.payload.endpoints) ?? 0)} endpoints at ${pair.fromLabel}, ${formatInt(num(surfaceAfter.payload.endpoints) ?? 0)} at ${pair.toLabel}`
          : "Endpoints added, removed and moved"
      }
      info="Endpoints are compared by method and path. An endpoint whose path changed while its method and handler stayed is listed once, with the path before."
      id="api"
      flush
    >
      {trend ? <ApiTrend repo={repo} trend={trend} /> : null}
      {items.length === 0 ? (
        <p className="px-5 pb-4 text-[13px] text-muted-foreground">
          {coverage ||
            (surfaceBefore && surfaceAfter
              ? "No endpoints with resolved paths were added, removed, moved or given another path in this pair."
              : "The export holds no list of endpoints for both snapshots, so endpoints are not compared.")}
        </p>
      ) : (
        <>
          <DataTable
            columns={moduleColumns}
            rows={moduleRows}
            rowKey={(row) => row.module}
            className="table-fixed"
            caption={`${formatInt(total)} ${exact ? "endpoint differences" : "exported endpoint differences"} by module.${coverage ? ` ${coverage}. Module counts use the exported endpoints.` : ""}`}
          />
          {modules.length > API_MODULES ? (
            <p className="border-t border-border px-5 py-2.5 text-xs text-muted-foreground">
              {moduleCoverage ? <span>Exported modules: {moduleCoverage}. </span> : null}
              <AppLink href={driftHref(state, { show: open === "api" ? "" : "api" }, "api")} scroll={false} className={linkSmall}>
                {open === "api" ? `Show the ${API_MODULES} modules with the most differences only` : `Show all ${modules.length} modules`}
              </AppLink>
            </p>
          ) : null}
          {apiModule ? (
            <div id="api-endpoints" className="scroll-mt-24 border-t border-border">
              <h3 className={cn("flex items-baseline gap-2 px-5 pt-4 pb-1", subTitle)}>
                {coverage || !exact ? "Exported endpoints of" : "Endpoints of"} <span className="font-mono text-[13px]">{apiModule}</span>
                <span className="text-xs font-normal text-faint tabular-nums">{rows.length}</span>
              </h3>
              <DataTable columns={columns} rows={rows} rowKey={(item) => item.note.id} empty={`No endpoint of ${apiModule} differs in this pair.`} />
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
}
