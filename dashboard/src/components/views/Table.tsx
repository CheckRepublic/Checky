import type { ReactNode } from "react";

import { DataTable, type Column } from "@/components/DataTable";
import { Fold } from "@/components/Fold";
import { NoteLink } from "@/components/NoteLink";
import { getManifest, getNoteIndex } from "@/lib/board";
import { formatDate } from "@/lib/format";
import type { Note, ThinkerType } from "@/lib/types";
import { cn } from "@/lib/utils";
import { fieldValue, runQuery, type ViewQuery } from "@/lib/viewQuery";

import { BlockCaption } from "./BlockCaption";
import { fieldLabel, formatNumber, isIsoDate, isNoteId, plainValue } from "./values";
import { blockFrame } from "./blocks";

interface TableProps {
  repo: string;
  query: ViewQuery;
  /** Fields of the notes, one per column. */
  columns: readonly string[];
  /** Thinker name to thinker type: sets the mark that says who wrote a row. */
  thinkerTypes?: Record<string, ThinkerType>;
}

const MAX_COLUMNS = 12;
const MAX_ROWS = 200;
/** Rows in view. The others open on request, so a query over every snapshot does not bury the blocks below it. */
const OPEN_ROWS = 15;
const MAX_IDS = 4;
const MAX_LIST = 8;

/**
 * A 3px left edge on the first cell says a model wrote the row; deterministic rows, the quiet default,
 * get none. A decision model is dashed, so it reads apart without colour. Every first cell reserves the
 * 3px (transparent, see EDGE), so rows with and without the edge keep one text line; the colour is
 * important because it has to win over that transparent default.
 */
const AUTHOR: Partial<Record<ThinkerType, string>> = {
  llm: "[&>td:first-child]:border-l-llm-strong!",
  decision_model: "[&>td:first-child]:border-dashed! [&>td:first-child]:border-l-dm-border!",
};
const EDGE =
  "[&_td:first-child]:border-l-[3px] [&_td:first-child]:border-l-transparent [&_th:first-child]:border-l-[3px] [&_th:first-child]:border-l-transparent";

// DataTable indents its outer cells to line up with a flush Panel edge. Inside a view the block already
// sits in the padding of its card, so the outer cells start at the text edge instead.
// The first cell keeps a little padding so its text clears the author edge.
const FLUSH = "[&_td:first-child]:pl-2.5 [&_th:first-child]:pl-2.5 [&_td:last-child]:pr-0 [&_th:last-child]:pr-0";

const clip = (text: string, length = 72) => (text.length > length ? `${text.slice(0, length - 3)}...` : text);

/** Notes of a query as rows. Every row links to its note. */
export async function Table({ repo, query, columns, thinkerTypes = {} }: TableProps) {
  const [result, index, manifest] = await Promise.all([runQuery(repo, query), getNoteIndex(repo), getManifest(repo)]);
  const fields = columns.slice(0, MAX_COLUMNS);
  const rows = result.notes.slice(0, MAX_ROWS);
  // A query without a frame returns a kind that exists per snapshot once per snapshot.
  // The rows then say which snapshot they belong to, or equal rows could not be told apart.
  const frames = new Map<string, string>([["repo", "repo"]]);
  for (const frame of [...(manifest?.all_snapshots ?? []), ...(manifest?.all_pairs ?? [])]) frames.set(frame.frame, frame.label);
  const severalFrames = !query.frame && new Set(rows.map((note) => note.frame)).size > 1;

  const cell = (note: Note, field: string): ReactNode => {
    const value = fieldValue(note, field);
    if (value === undefined || value === null || value === "" || (Array.isArray(value) && value.length === 0)) return <span className="text-faint">none</span>;
    if (field === "id") return <NoteLink repo={repo} id={note.id} />;
    if (Array.isArray(value) && value.every(isNoteId)) {
      // a list of note ids, for example the members of a topic: each one is a link
      return (
        <span className="flex flex-col items-start gap-0.5">
          {value.slice(0, MAX_IDS).map((id) => {
            const other = index.get(id);
            return (
              <NoteLink key={id} repo={repo} id={id} title={other?.summary}>
                {other?.summary ? clip(other.summary) : undefined}
              </NoteLink>
            );
          })}
          {value.length > MAX_IDS ? <span className="text-faint">and {value.length - MAX_IDS} more</span> : null}
        </span>
      );
    }
    if (typeof value === "number") return formatNumber(value);
    if (isIsoDate(value)) return <span className="font-mono whitespace-nowrap tabular-nums">{formatDate(value)}</span>;
    if (isNoteId(value)) {
      const other = index.get(value);
      return <NoteLink repo={repo} id={value}>{other ? other.summary || value : undefined}</NoteLink>;
    }
    // a long list, for example the 30 modules of a cycle, is cut: the note holds all of it
    const text = Array.isArray(value) && value.length > MAX_LIST ? `${plainValue(value.slice(0, MAX_LIST))} and ${value.length - MAX_LIST} more` : plainValue(value);
    if (field === "summary" || field === "title") {
      return (
        <NoteLink repo={repo} id={note.id}>
          {text}
        </NoteLink>
      );
    }
    return text;
  };

  const numeric = (field: string) => rows.length > 0 && rows.every((note) => {
    const value = fieldValue(note, field);
    return value === undefined || value === null || typeof value === "number";
  }) && rows.some((note) => typeof fieldValue(note, field) === "number");

  const authorRow = (note: Note): string | undefined => {
    const type = thinkerTypes[note.thinker];
    return type ? AUTHOR[type] : undefined;
  };

  const tableColumns: Column<Note>[] = [
    ...(severalFrames
      ? [
          {
            id: "__frame",
            header: <span title="The snapshot or pair the note belongs to">Snapshot</span>,
            nowrap: true,
            cell: (note: Note) => <span className="font-mono text-xs">{frames.get(note.frame) ?? note.frame}</span>,
          } satisfies Column<Note>,
        ]
      : []),
    ...fields.map((field, position): Column<Note> => {
      const isNumber = numeric(field);
      return {
        id: `${position}:${field}`,
        header: <span title={field}>{fieldLabel(field)}</span>,
        numeric: isNumber,
        nowrap: field === "valid_from" || field === "id",
        cell: (note) => cell(note, field),
      };
    }),
    ...(fields.includes("id")
      ? []
      : [{ id: "__note", header: "Note", nowrap: true, cell: (note: Note) => <NoteLink repo={repo} id={note.id} className="text-[11px] text-faint no-underline hover:text-primary" /> } satisfies Column<Note>]),
  ];

  return (
    <figure className={blockFrame}>
      <BlockCaption name="Table" query={query} result={result} shown={rows.length} />
      <div className="min-w-0">
        <DataTable
          className={cn(FLUSH, EDGE)}
          columns={tableColumns}
          rows={rows.slice(0, OPEN_ROWS)}
          rowKey={(note) => note.id}
          rowClassName={authorRow}
          empty="No note matches this query."
        />
        {rows.length > OPEN_ROWS ? (
          <Fold
            className="border-t border-border pt-2"
            contentClassName="mt-2"
            summary={
              <>
                Show {rows.length - OPEN_ROWS} more {rows.length - OPEN_ROWS === 1 ? "row" : "rows"}
                {result.total > rows.length ? ` of ${result.total.toLocaleString("en-US")} notes` : ""}
              </>
            }
          >
            <DataTable className={cn(FLUSH, EDGE)} columns={tableColumns} rows={rows.slice(OPEN_ROWS)} rowKey={(note) => note.id} rowClassName={authorRow} />
          </Fold>
        ) : null}
      </div>
    </figure>
  );
}
