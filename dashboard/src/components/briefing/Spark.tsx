import { seriesSummary } from "@/lib/chartSummary";
import { shortDay } from "@/lib/today";
import { cn } from "@/lib/utils";

import { formatCount } from "./words";

const WIDTH = 120;
const HEIGHT = 28;
const PAD = 3;

interface SparkProps {
  points: readonly { date: string; value: number }[];
  /** What the line counts, for the text a screen reader gets. */
  label: string;
  className?: string;
}

/** The values of the last days as a small line that draws once. It stretches to the width of its box. */
export function Spark({ points, label, className }: SparkProps) {
  if (points.length < 2) return null;
  const values = points.map((point) => point.value);
  const low = Math.min(...values);
  const high = Math.max(...values);
  const x = (index: number) => PAD + (index * (WIDTH - 2 * PAD)) / (points.length - 1);
  // A flat series is a line through the middle.
  const y = (value: number) => (high === low ? HEIGHT / 2 : HEIGHT - PAD - ((value - low) * (HEIGHT - 2 * PAD)) / (high - low));
  const first = points[0]!;
  const last = points.at(-1)!;
  // The points are days for a key figure and snapshots for a structure line, so the text names the two dates only.
  const title = `${label}: ${formatCount(first.value)} on ${shortDay(first.date)}, ${formatCount(last.value)} on ${shortDay(last.date)}, lowest ${formatCount(low)}, highest ${formatCount(high)}`;
  // What Checky reads of the line: its peak with the day, the two ends, the low and the average.
  const data = seriesSummary(label, points.map((point) => ({ at: shortDay(point.date), value: point.value })), formatCount);
  return (
    <svg
      className={cn("briefing-draw block h-7 w-full", className)}
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      preserveAspectRatio="none"
      role="img"
      aria-label={title}
      data-checky-data={data}
    >
      <title>{title}</title>
      <polyline
        className="fill-none stroke-chart-1 [stroke-linecap:round] [stroke-linejoin:round] [stroke-width:1.5] [vector-effect:non-scaling-stroke]"
        points={points.map((point, index) => `${x(index).toFixed(1)},${y(point.value).toFixed(1)}`).join(" ")}
      />
    </svg>
  );
}
