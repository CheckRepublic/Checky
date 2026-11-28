import type { ReactNode } from "react";

import type { Note } from "@/lib/types";

import { LevelChip } from "./LevelChip";
import { NoteLink } from "./NoteLink";
import styles from "./PayloadView.module.css";

interface PayloadViewProps {
  repo: string;
  value: Record<string, unknown>;
  /** Top-level fields that are drawn elsewhere on the page. */
  skip?: readonly string[];
  /** Notes by id. A note id in the payload is then shown with the summary of its note. */
  notes?: ReadonlyMap<string, Note>;
}

/** What the render functions need on every level. */
interface Scope {
  repo: string;
  notes?: ReadonlyMap<string, Note>;
}

const NOTE_ID = /^n_[0-9a-f]{6,}$/;
const URL = /^https?:\/\/\S+$/;
const MAX_ITEMS = 30;
const MAX_COLUMNS = 8;

type Primitive = string | number | boolean | null | undefined;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isPrimitive(value: unknown): value is Primitive {
  return value === null || value === undefined || typeof value !== "object";
}

function label(key: string): string {
  return key.replace(/_/g, " ");
}

function primitive(scope: Scope, value: Primitive): ReactNode {
  if (value === null || value === undefined) return <span className={styles.none}>none</span>;
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "number") {
    return <span className={styles.number}>{Number.isInteger(value) ? value : Number(value.toFixed(4))}</span>;
  }
  if (NOTE_ID.test(value)) {
    const note = scope.notes?.get(value);
    if (!note) return <NoteLink repo={scope.repo} id={value} />;
    return (
      <span className={styles.note}>
        <LevelChip level={note.level} />
        <NoteLink repo={scope.repo} id={value} className={styles.noteText}>
          {note.summary || value}
        </NoteLink>
      </span>
    );
  }
  if (URL.test(value)) {
    return (
      <a href={value} target="_blank" rel="noreferrer" className={styles.url}>
        {value}
      </a>
    );
  }
  if (value.includes("\n") || value.length > 200) return <pre className={styles.block}>{value}</pre>;
  return <span className={styles.string}>{value}</span>;
}

function compact(value: unknown): ReactNode {
  return <code className={styles.compact}>{JSON.stringify(value)}</code>;
}

function more(total: number): ReactNode {
  return total > MAX_ITEMS ? <p className={styles.more}>{total - MAX_ITEMS} more are in the raw JSON.</p> : null;
}

function list(scope: Scope, items: unknown[], depth: number): ReactNode {
  if (items.length === 0) return <span className={styles.none}>none</span>;
  const shown = items.slice(0, MAX_ITEMS);

  if (shown.every(isPrimitive)) {
    return (
      <>
        <ul className={styles.inline}>
          {shown.map((item, index) => (
            <li key={index}>{primitive(scope, item)}</li>
          ))}
        </ul>
        {more(items.length)}
      </>
    );
  }

  if (shown.every(isRecord)) {
    const columns: string[] = [];
    for (const row of shown) {
      for (const key of Object.keys(row)) {
        if (!columns.includes(key) && columns.length < MAX_COLUMNS) columns.push(key);
      }
    }
    return (
      <>
        <div className={styles.scroll}>
          <table className={styles.table}>
            <thead>
              <tr>
                {columns.map((column) => (
                  <th key={column}>{label(column)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map((row, index) => (
                <tr key={index}>
                  {columns.map((column) => (
                    <td key={column}>{isPrimitive(row[column]) ? primitive(scope, row[column]) : compact(row[column])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {more(items.length)}
      </>
    );
  }

  return (
    <>
      <ul className={styles.rows}>
        {shown.map((item, index) => (
          <li key={index}>{render(scope, item, depth + 1)}</li>
        ))}
      </ul>
      {more(items.length)}
    </>
  );
}

function fields(scope: Scope, value: Record<string, unknown>, depth: number, skip: readonly string[] = []): ReactNode {
  const entries = Object.entries(value).filter(([key]) => !skip.includes(key));
  if (entries.length === 0) return <span className={styles.none}>empty</span>;
  return (
    <dl className={styles.fields}>
      {entries.map(([key, item]) => (
        <div key={key} className={styles.field}>
          <dt>{label(key)}</dt>
          <dd>{render(scope, item, depth + 1)}</dd>
        </div>
      ))}
    </dl>
  );
}

function render(scope: Scope, value: unknown, depth: number): ReactNode {
  if (isPrimitive(value)) return primitive(scope, value);
  if (Array.isArray(value)) return list(scope, value, depth);
  if (isRecord(value)) return depth < 3 ? fields(scope, value, depth) : compact(value);
  return compact(value);
}

/** The payload of a note as labelled fields. Note ids inside the payload become links. */
export function PayloadView({ repo, value, skip, notes }: PayloadViewProps) {
  return <div className={styles.payload}>{fields({ repo, notes }, value, 0, skip)}</div>;
}
