import "server-only";

import { getManifest, getNotes } from "./board";
import { isRecord, num, str } from "./payload";
import type { Note } from "./types";

// The query of a view spec, on top of board.ts.
// A generic component (Table, Chart, Graph, Timeline) names a query and the fields to show.

export type Scalar = string | number | boolean | null;

export interface ViewQuery {
  kind: string;
  where?: Record<string, Scalar>;
  /** Lower bound for valid_from, inclusive. */
  from?: string;
  /** Upper bound for valid_from, inclusive. A date without time includes the whole day. */
  to?: string;
  /** Frame key ("snap:...", "pair:...", "repo") or the label of a snapshot or pair. */
  frame?: string;
  limit?: number;
}

export interface QueryResult {
  notes: Note[];
  /** Matches before the limit of the query was applied. */
  total: number;
}

const KIND = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
const DATE = /^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}Z)?$/;

function isScalar(value: unknown): value is Scalar {
  return value === null || typeof value === "string" || typeof value === "number" || typeof value === "boolean";
}

/** Checks the shape of a query from a spec. Returns an error text when it cannot be used. */
export function parseQuery(raw: unknown): { query: ViewQuery } | { error: string } {
  if (!isRecord(raw)) return { error: "the query is missing" };
  const kind = str(raw.kind);
  if (!KIND.test(kind)) return { error: "the query names no kind" };

  const query: ViewQuery = { kind };
  if (isRecord(raw.where)) {
    const where: Record<string, Scalar> = {};
    for (const [field, value] of Object.entries(raw.where)) {
      if (!isScalar(value)) return { error: `the value of ${field} must be text, a number, true, false or null` };
      where[field] = value;
    }
    query.where = where;
  }
  for (const bound of ["from", "to"] as const) {
    const value = raw[bound];
    if (value === undefined || value === null || value === "") continue;
    if (typeof value !== "string" || !DATE.test(value)) return { error: `"${bound}" must be YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ` };
    query[bound] = value;
  }
  if (typeof raw.frame === "string" && raw.frame) query.frame = raw.frame;
  if (raw.limit !== undefined && raw.limit !== null) {
    const limit = num(raw.limit);
    if (limit === null || !Number.isInteger(limit) || limit < 1) return { error: '"limit" must be a whole number from 1' };
    query.limit = limit;
  }
  return { query };
}

/** A payload field. A dot goes into a nested object. A missing step gives null. A path does not go into lists. */
function payloadValue(payload: Record<string, unknown>, field: string): unknown {
  let value: unknown = payload;
  for (const part of (field.startsWith("payload.") ? field.slice("payload.".length) : field).split(".")) {
    if (!isRecord(value) || !Object.hasOwn(value, part)) return null;
    value = value[part];
  }
  return value;
}

/**
 * Value of a field of a note, as docs/views.md defines it (field_value in views.py). The base fields are
 * summary, valid_from, status, level, confidence, id, subject and subject.ref. Every other name is a field
 * of the payload. "subject" and "subject.ref" are lists. A field the note does not have is null.
 */
export function fieldValue(note: Note, field: string): unknown {
  switch (field) {
    case "summary":
      return note.summary;
    case "valid_from":
      return note.valid_from;
    case "status":
      return note.status;
    case "level":
      return note.level;
    case "confidence":
      return note.confidence;
    case "id":
      return note.id;
    case "subject":
      return note.subject.map((subject) => `${subject.type}:${subject.ref}`);
    case "subject.ref":
      return note.subject.map((subject) => subject.ref);
    default:
      return payloadValue(note.payload, field);
  }
}

/** One row of a generic block: a note, or one entry of a list inside a note (docs/adr/0345). */
export interface ViewRow {
  note: Note;
  /** Unique among the rows of a block. */
  key: string;
  /** The entry of the list. null: the row is the note itself. */
  entry: Record<string, unknown> | null;
}

/**
 * The entries of a list or an object inside a payload, as rows (rows_of in views.py). An entry of a list is a
 * row, a plain value becomes {value}. An object gives one row per key: {key, ...fields} or {key, value}.
 */
export function entriesOf(note: Note, path: string): Record<string, unknown>[] {
  const value = payloadValue(note.payload, path);
  if (Array.isArray(value)) return value.map((entry) => (isRecord(entry) ? entry : { value: entry }));
  if (isRecord(value)) return Object.entries(value).map(([key, entry]) => (isRecord(entry) ? { key, ...entry } : { key, value: entry }));
  return [];
}

/** The rows of a block: the notes, or with `rows` the entries of that list in each note. */
export function expandRows(notes: readonly Note[], rows?: string): ViewRow[] {
  if (!rows) return notes.map((note) => ({ note, key: note.id, entry: null }));
  return notes.flatMap((note) => entriesOf(note, rows).map((entry, index) => ({ note, key: `${note.id}:${index}`, entry })));
}

/** The value of a field of a row: a field of the entry, or of the note when the row is a note. */
export function rowValue(row: ViewRow, field: string): unknown {
  return row.entry ? payloadValue(row.entry, field) : fieldValue(row.note, field);
}

/** The first element of a list, or the value itself. Chart and Timeline show one value per note. */
export function firstValue(value: unknown): unknown {
  return Array.isArray(value) ? (value[0] ?? null) : value;
}

// Strict equality: 1 equals 1.0, true does not equal 1, "1" does not equal 1.
const same = (value: unknown, expected: Scalar): boolean => (value === undefined ? null : value) === expected;

function matches(note: Note, field: string, expected: Scalar): boolean {
  const value = fieldValue(note, field);
  return Array.isArray(value) ? value.some((entry) => same(entry, expected)) : same(value, expected);
}

/** Turns the label of a snapshot or pair into its frame key. Other values are taken as a key. Light frames count too. */
export async function resolveFrame(repo: string, frame: string): Promise<string> {
  const manifest = await getManifest(repo);
  if (!manifest || frame === "repo") return frame;
  const frames = [...manifest.all_snapshots, ...manifest.all_pairs];
  return frames.find((entry) => entry.frame === frame || entry.label === frame)?.frame ?? frame;
}

/**
 * The current notes of one kind that match a query, sorted by valid_from and then by id.
 * Same steps and order as run_query in views.py: frame, where, from and to as text, sort, limit.
 * Without a limit all matches are returned. A component that draws fewer says so itself.
 */
export async function runQuery(repo: string, query: ViewQuery): Promise<QueryResult> {
  const all = await getNotes(repo, query.kind);
  const frame = query.frame ? await resolveFrame(repo, query.frame) : null;
  const where = Object.entries(query.where ?? {});
  const { from, to } = query;

  const hits = all.filter((note) => {
    if (frame !== null && note.frame !== frame) return false;
    if (!where.every(([field, expected]) => matches(note, field, expected))) return false;
    // a bound may be a day or a second: compare on as many characters as the bound has
    if (from && note.valid_from.slice(0, from.length) < from) return false;
    if (to && note.valid_from.slice(0, to.length) > to) return false;
    return true;
  });
  hits.sort((a, b) => (a.valid_from < b.valid_from ? -1 : a.valid_from > b.valid_from ? 1 : a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  return { notes: query.limit ? hits.slice(0, query.limit) : hits, total: hits.length };
}

/** A query as one readable line, for the caption of a block. */
export function describeQuery(query: ViewQuery): string {
  const parts = [query.kind];
  // the id of one note is no reading: the count beside the query says it is one note
  for (const [field, value] of Object.entries(query.where ?? {})) if (field !== "id") parts.push(`${field} = ${String(value)}`);
  if (query.frame) parts.push(`frame ${query.frame}`);
  if (query.from || query.to) parts.push(`${query.from ?? "start"} to ${query.to ?? "now"}`);
  if (query.limit) parts.push(`limit ${query.limit}`);
  return parts.join(", ");
}
