// Scales and labels of the small server-drawn charts over time (docs/adr/0106). The drift page and the
// org overview draw their small multiples with these, so both read the same at the same size.

import { formatNumber, niceTicks } from "./values";

/** 716214 gives "716k", 1463672 gives "1.46M". Small numbers stay as they are. */
export function compact(value: number): string {
  const abs = Math.abs(value);
  if (abs >= 1_000_000) return `${(value / 1_000_000).toFixed(abs >= 10_000_000 ? 1 : 2)}M`;
  if (abs >= 10_000) return `${Math.round(value / 1000)}k`;
  return formatNumber(value);
}

/** The change from the first to the last value as a percentage, or in words when a percentage says nothing. */
export function relativeChange(first: number, last: number): string {
  if (first === last) return "no change";
  if (first === 0) return `from 0 to ${formatNumber(last)}`;
  const percent = ((last - first) / Math.abs(first)) * 100;
  const rounded = Math.abs(percent) >= 10 ? percent.toFixed(0) : percent.toFixed(1);
  return `${percent > 0 ? "+" : ""}${rounded}%`;
}

export interface TimeDomain {
  min: number;
  max: number;
  /** Years whose first day lies inside the domain, for the ticks of the time axis. */
  years: number[];
}

/** The shared time axis of a set of charts. null when no time is valid. */
export function timeDomain(times: readonly number[]): TimeDomain | null {
  const valid = times.filter((time) => !Number.isNaN(time));
  if (valid.length === 0) return null;
  const min = Math.min(...valid);
  const max = Math.max(...valid);
  const years: number[] = [];
  for (let year = new Date(min).getUTCFullYear() + 1; Date.UTC(year, 0, 1) <= max; year++) years.push(year);
  return { min, max, years };
}

/** Horizontal position of a time in a plot that starts at `left` and is `width` wide. One point in time sits in the middle. */
export function timeX(domain: TimeDomain, time: number, left: number, width: number): number {
  return domain.max === domain.min ? left + width / 2 : left + ((time - domain.min) / (domain.max - domain.min)) * width;
}

/** Ticks of the value axis. A small count keeps the zero line, so one more cycle does not look like a jump. */
export function valueTicks(low: number, high: number, count = 3): { ticks: number[]; min: number; max: number } {
  const ticks = niceTicks(low < 10 ? Math.min(0, low) : low, high, count);
  return { ticks, min: ticks[0] ?? 0, max: ticks.at(-1) ?? 1 };
}
