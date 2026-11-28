import { Badge } from "@/components/ui/badge";
import { formatDate } from "@/lib/format";
import type { LinePoint } from "@/lib/today";

import { Spark } from "./Spark";
import { formatCount } from "./words";

// The measures where a rise is a reason to look: a cycle is a tangle, however small. A rise in the number
// of dependencies or files is growth, so it gets no tone.
const WARN_WHEN_MORE = new Set(["repo.file_cycle_count", "modules_in_cycle"]);

export type TrendTag = "more" | "fewer" | "same";

/** The word for the step from the first value of a line to its last one. It never says better or worse. */
export function trendTag(before: number, after: number): TrendTag {
  return after > before ? "more" : after < before ? "fewer" : "same";
}

interface TrendRowProps {
  /** The key of the line in the facts: "repo.module_edges", "repo.file_cycle_count", "modules_in_cycle" or "repo.files". */
  metric: string;
  label: string;
  /** One point per daily snapshot, oldest first. */
  points: readonly LinePoint[];
}

/**
 * One structure line of the strip "Within the usual range": the label, the line of the last days,
 * the first and the last value, and one word for the step between them.
 */
export function TrendRow({ metric, label, points }: TrendRowProps) {
  const first = points[0];
  const last = points.at(-1);
  if (!first || !last) return null;
  const tag = trendTag(first.value, last.value);
  const warn = tag === "more" && WARN_WHEN_MORE.has(metric);
  const span = points.length > 1 ? `${formatCount(first.value)} on ${formatDate(first.date)}, ${formatCount(last.value)} on ${formatDate(last.date)}` : `${formatCount(last.value)} on ${formatDate(last.date)}`;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 py-2.5 sm:grid-cols-[minmax(0,11rem)_minmax(0,1fr)_auto]" data-trend-row={metric}>
      <span className="text-sm leading-snug text-foreground">{label}</span>
      <span className="max-sm:order-last max-sm:col-span-2">
        <Spark points={points} label={label} />
      </span>
      <span className="flex items-center justify-end gap-2" title={span}>
        <span className="text-sm font-semibold whitespace-nowrap text-foreground tabular-nums">
          {points.length > 1 ? (
            <>
              {formatCount(first.value)}
              <span className="px-1 font-normal text-muted-foreground" aria-hidden="true">
                →
              </span>
              <span className="sr-only"> to </span>
              {formatCount(last.value)}
            </>
          ) : (
            formatCount(last.value)
          )}
        </span>
        {/* All three words get the same width, so the numbers of the rows end at one edge. One value alone has no step to name. */}
        {points.length > 1 ? (
          <Badge variant={warn ? "warning" : "neutral"} className="min-w-[3.25rem]">
            {tag}
          </Badge>
        ) : null}
      </span>
    </div>
  );
}
