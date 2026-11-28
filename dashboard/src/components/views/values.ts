import { formatDate, formatInt } from "@/lib/format";

// How a field value of a note reads in a table, a chart or a time line.

const WORDS: Record<string, string> = { pr: "PR", id: "id", loc: "LOC", api: "API", adr: "ADR", ci: "CI", url: "URL" };

/** "factors.severity" -> "Severity", "valid_from" -> "Valid from", "subject.ref" -> "Subject". */
export function fieldLabel(field: string): string {
  if (field === "subject.ref" || field === "subject") return "Subject";
  const last = field.split(".").at(-1) ?? field;
  const words = last.split("_").map((word) => WORDS[word] ?? word);
  const text = words.join(" ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function isIsoDate(value: unknown): value is string {
  return typeof value === "string" && /^\d{4}-\d{2}-\d{2}($|T)/.test(value) && !Number.isNaN(Date.parse(value));
}

export function isNoteId(value: unknown): value is string {
  return typeof value === "string" && /^n_[0-9a-f]{8,}$/.test(value);
}

/** Whole numbers with thousands separators, other numbers with at most three significant decimals. */
export function formatNumber(value: number): string {
  if (Number.isInteger(value)) return formatInt(value);
  const abs = Math.abs(value);
  if (abs >= 100) return value.toFixed(0);
  if (abs >= 10) return value.toFixed(1);
  if (abs >= 0.01) return value.toFixed(2);
  return value.toPrecision(2);
}

/** A value as plain text, for labels and tooltips. */
export function plainValue(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "number") return formatNumber(value);
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "string") return isIsoDate(value) ? formatDate(value) : value;
  if (Array.isArray(value)) return value.map(plainValue).filter(Boolean).join(", ");
  try {
    const text = JSON.stringify(value);
    return text.length > 120 ? `${text.slice(0, 117)}...` : text;
  } catch {
    return "";
  }
}

/** Ticks at round numbers that cover min to max. */
export function niceTicks(min: number, max: number, count = 4): number[] {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [0, 1];
  if (min === max) {
    if (min === 0) return [0, 1];
    const pad = Math.abs(min) * 0.5;
    min -= pad;
    max += pad;
  }
  const rough = (max - min) / Math.max(1, count);
  const power = 10 ** Math.floor(Math.log10(rough));
  const unit = [1, 2, 2.5, 5, 10].find((step) => step * power >= rough) ?? 10;
  const step = unit * power;
  const first = Math.floor(min / step) * step;
  const ticks: number[] = [];
  for (let value = first; value < max + step * 0.999; value += step) ticks.push(Number(value.toPrecision(12)));
  return ticks;
}
