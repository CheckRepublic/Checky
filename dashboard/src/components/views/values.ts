import { formatDate, formatFineShare, formatInt } from "@/lib/format";
import { isRecord } from "@/lib/payload";
import { formatMinutes } from "@/lib/reviewDepth";

// How a field value of a note reads in a table, a chart or a time line.

const WORDS: Record<string, string> = { pr: "PR", prs: "PRs", id: "id", loc: "LOC", api: "API", adr: "ADR", ci: "CI", url: "URL", ai: "AI", n: "Count" };
// A last step that says nothing alone ("latest.value") takes the step before it: "Latest".
const HOLLOW = new Set(["value", "name", "label"]);

/** "factors.severity" -> "Severity", "valid_from" -> "Valid from", "subject.ref" -> "Subject". */
export function fieldLabel(field: string): string {
  if (field === "subject.ref" || field === "subject") return "Subject";
  const steps = field.split(".");
  const last = (steps.length > 1 && HOLLOW.has(steps.at(-1) ?? "") ? steps.at(-2) : steps.at(-1)) ?? field;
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
  if (Array.isArray(value)) return value.some((entry) => isRecord(entry)) ? countText(value.length) : value.map(plainValue).filter(Boolean).join(", ");
  // an object is never printed as JSON: its plain values read as "name value", and what is nested is counted
  if (isRecord(value)) {
    const parts = Object.entries(value)
      .filter(([, entry]) => entry !== null && typeof entry !== "object")
      .slice(0, 4)
      .map(([key, entry]) => `${fieldLabel(key).toLowerCase()} ${plainValue(entry)}`);
    const more = Object.keys(value).length - parts.length;
    return parts.length > 0 ? parts.join(", ") + (more > 0 ? ` and ${more} more` : "") : countText(Object.keys(value).length);
  }
  return "";
}

const countText = (count: number) => `${count.toLocaleString("en-US")} ${count === 1 ? "entry" : "entries"}`;

/** True for a list of objects or an object: a value a cell cannot show as one reading. */
export function isNested(value: unknown): boolean {
  return isRecord(value) || (Array.isArray(value) && value.some((entry) => isRecord(entry)));
}

/** What a cell says of a nested value: how much is inside, never its JSON. */
export function nestedText(value: unknown): string {
  return countText(Array.isArray(value) ? value.length : isRecord(value) ? Object.keys(value).length : 0);
}

const SHARE = /(^|_)(share|ratio)(_|$)/;
const MINUTES = /(^|_)minutes(_|$)/;

/** A change as a signed percentage: "+12%", "−60%", "0%". */
export function formatChange(value: number): string {
  const percent = value * 100;
  const text = Math.abs(percent) < 9.95 && percent !== 0 ? Math.abs(percent).toFixed(1) : Math.round(Math.abs(percent)).toLocaleString("en-US");
  return `${percent > 0 ? "+" : percent < 0 ? "−" : ""}${text}%`;
}

/** A number of a row: as its prepare step says (a share, a change), else by the name of its field. */
export function formatRowNumber(row: { entry: Record<string, unknown> | null; formats?: Record<string, string> }, field: string, value: number): string {
  const format = row.formats?.[field];
  if (format === "change") return formatChange(value);
  if (format === "share") return formatFineShare(value);
  return formatFieldNumber(value, field, row.entry);
}

/**
 * A number of a field as the reader expects it: a share from 0 to 1 as a percentage, minutes as a time.
 * The field name says which ("thin_share", "median_minutes"), or the "unit" or "id" of the same entry does.
 */
export function formatFieldNumber(value: number, field: string, entry?: Record<string, unknown> | null): string {
  const name = field.replaceAll(".", "_");
  const unit = typeof entry?.unit === "string" ? entry.unit : "";
  const id = typeof entry?.id === "string" ? entry.id : "";
  const measured = /(^|_)(value|latest|baseline|before|after)$/.test(name) || name === "value";
  if ((SHARE.test(name) || (measured && (unit === "share" || SHARE.test(id)))) && value >= 0 && value <= 1) return formatFineShare(value);
  if (MINUTES.test(name) || (measured && (unit === "minutes" || MINUTES.test(id)))) return formatMinutes(value);
  return formatNumber(value);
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
