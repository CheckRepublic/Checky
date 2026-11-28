import type { ReactNode } from "react";

import styles from "./Measures.module.css";

const INT = new Intl.NumberFormat("en-US");

/** A measured value as text. Numbers keep at most four decimals. */
export function formatMeasure(value: unknown): string {
  if (value === null || value === undefined) return "none";
  if (typeof value === "number") return Number.isInteger(value) ? INT.format(value) : String(Number(value.toFixed(4)));
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return value.length === 0 ? "none" : value.map((item) => formatMeasure(item)).join(", ");
  return JSON.stringify(value);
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
  if (entries.length === 0) return <p className={styles.empty}>{empty}</p>;
  const shown = limit ? entries.slice(0, limit) : entries;
  return (
    <dl className={styles.measures}>
      {shown.map(([key, value]) => (
        <div key={key} className={styles.measure}>
          <dt>{measureLabel(key)}</dt>
          <dd>{formatMeasure(value)}</dd>
        </div>
      ))}
      {entries.length > shown.length ? <div className={styles.more}>{entries.length - shown.length} more on the finding page</div> : null}
    </dl>
  );
}
