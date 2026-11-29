import { formatInt } from "@/lib/format";

export const percent = (share: number) => `${(share * 100).toFixed(share * 100 >= 10 ? 0 : 1)}%`;

/** Decimals a number needs, at most two. */
function decimalsOf(value: number | null): number {
  if (value === null || Number.isInteger(value)) return 0;
  return Number.isInteger(Math.round(value * 100) / 10) ? 1 : 2;
}

/** A number for a table cell. Numbers that stand next to each other get the same decimals. */
export function show(value: number | null, isShare = false, beside: number | null = null): string {
  if (value === null) return "";
  if (isShare) return percent(value);
  const decimals = Math.abs(value) >= 1000 ? 0 : Math.max(decimalsOf(value), decimalsOf(beside));
  return value.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

export const plural = (count: number, one: string, many: string) => `${formatInt(count)} ${count === 1 ? one : many}`;

/** A field that holds a share of a group, by its name. */
export const isShare = (key: string) => key.startsWith("share_") || key.endsWith("_share");
