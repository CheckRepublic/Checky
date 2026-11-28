import type { ReactNode } from "react";

const INT = new Intl.NumberFormat("en-US");

/** A measured value as text. Numbers keep at most four decimals. */
export function formatMeasure(value: unknown): string {
  if (value === null || value === undefined) return "none";
  if (typeof value === "number") return Number.isInteger(value) ? INT.format(value) : String(Number(value.toFixed(4)));
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "string") return value;
  if (Array.isArray(value)) {
    if (value.length === 0) return "none";
    // A list of records is a small table. Here it shows as a count, and the finding page draws the table.
    if (value.some(isStructured)) return `${value.length} ${value.length === 1 ? "entry" : "entries"}`;
    return value.map((item) => formatMeasure(item)).join(", ");
  }
  const fields = Object.keys(value).length;
  return `${fields} ${fields === 1 ? "field" : "fields"}`;
}

/** True for a measured value that is a record or a list with records: it needs more room than one table cell. */
export function isStructured(value: unknown): boolean {
  return typeof value === "object" && value !== null && (!Array.isArray(value) || value.some((item) => typeof item === "object" && item !== null));
}

export const measureLabel = (key: string): string => key.replace(/_/g, " ");

interface MeasuresProps {
  measures: Record<string, unknown>;
  /** Shows at most this many values and says how many are left out. */
  limit?: number;
  empty?: ReactNode;
}

/** The values a detector measured, as name and value. Mono digits: these are measurements. */
export function Measures({ measures, limit, empty = "No measured value." }: MeasuresProps) {
  const entries = Object.entries(measures);
  if (entries.length === 0) return <p className="text-xs text-faint">{empty}</p>;
  const shown = limit ? entries.slice(0, limit) : entries;
  return (
    // Subgrid rows keep every value in one column however long the names are.
    <dl className="m-0 grid min-w-0 grid-cols-[minmax(0,max-content)_minmax(0,1fr)] gap-x-3.5">
      {shown.map(([key, value]) => (
        <div key={key} className="col-span-full grid grid-cols-subgrid items-baseline border-b border-border py-1 last:border-b-0">
          <dt className="text-xs text-muted-foreground">{measureLabel(key)}</dt>
          <dd className="m-0 min-w-0 font-mono text-[12.5px] tabular-nums [overflow-wrap:anywhere]">{formatMeasure(value)}</dd>
        </div>
      ))}
      {entries.length > shown.length ? <div className="col-span-full pt-1 text-xs text-faint">{entries.length - shown.length} more on the finding page</div> : null}
    </dl>
  );
}
