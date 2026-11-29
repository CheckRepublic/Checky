import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export interface PairBar {
  /** What the bar stands for: "before", "after", "marked". */
  label: string;
  /** Null when the value was not measured: the bar is left out and only `text` is shown. */
  value: number | null;
  /** The value as the reader sees it: "4", "47%", "not measured". */
  text: string;
  /** A short addition after the value, for example "38 changes". */
  note?: string;
  /** "main" is the group the page is about, "compare" what it is set against. */
  tone: "main" | "compare";
  /** A group too small for a stable share: drawn hollow and dashed, as the partial quarter of the quarter charts. */
  hollow?: boolean;
}

interface PairBarsProps {
  /** The measure: "Median files per change". Also the accessible name of the bars. */
  label: string;
  /** What is shown in place of `label`, for a label that needs markup, such as a file name with break points. */
  labelNode?: ReactNode;
  /** One line under the measure, for its unit or how it is counted. */
  hint?: ReactNode;
  bars: readonly PairBar[];
  /** The value that fills the track. 1 for shares, so every share sits on the same 0 to 100% scale. */
  max: number;
  /** What Checky reads of the bars (docs/adr/0301). */
  summary: string;
  /** How the main bar differs from the other: "+29%", "+21 points". */
  delta?: string;
  /** Label, track and value of a bar on one line, for short labels in a narrow column. The note moves under the label. */
  inline?: boolean;
  className?: string;
}

/**
 * Two or three values of one measure as horizontal bars from zero, in the one hue of the charts
 * (docs/adr/0106). Every bar prints its label and value, so the lighter fill of the compared group is
 * never the only way to tell the bars apart.
 */
export function PairBars({ label, labelNode, hint, bars, max, summary, delta, inline = false, className }: PairBarsProps) {
  return (
    <figure className={cn("m-0 flex min-w-0 flex-col gap-2", className)} data-checky-data={summary}>
      <figcaption className="flex min-w-0 flex-col">
        <span className="flex items-baseline justify-between gap-3">
          <span className="min-w-0 text-[13px] font-medium text-foreground [overflow-wrap:anywhere]">{labelNode ?? label}</span>
          {/* Neutral on purpose: green and red say better and worse in this app, and a difference here is neither. */}
          {delta ? <span className="shrink-0 text-[13px] font-semibold text-foreground tabular-nums">{delta}</span> : null}
        </span>
        {hint ? <span className="text-xs text-muted-foreground">{hint}</span> : null}
      </figcaption>
      <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label={label}>
        {bars.map((bar, index) => {
          const share = bar.value === null || max <= 0 ? 0 : Math.min(1, Math.max(0, bar.value / max));
          const fill = cn(
            "block h-full rounded-full",
            bar.hollow ? "border border-dashed border-chart-1 bg-chart-1/15" : bar.tone === "main" ? "bg-chart-1" : "bg-chart-1/40",
            share > 0 && "min-w-0.5",
          );
          const value = <span className={cn("shrink-0 tabular-nums", bar.value === null ? "text-faint" : "font-medium text-foreground")}>{bar.text}</span>;
          if (inline) {
            return (
              <li key={`${bar.label}:${index}`} className="grid min-w-0 grid-cols-[minmax(0,6rem)_minmax(2rem,1fr)_auto] items-center gap-x-2.5 text-[13px]">
                <span className="flex min-w-0 flex-col text-muted-foreground">
                  <span className="truncate">{bar.label}</span>
                  {bar.note ? <span className="text-xs text-faint tabular-nums">{bar.note}</span> : null}
                </span>
                {bar.value === null ? (
                  <span aria-hidden="true" />
                ) : (
                  <span aria-hidden="true" className="block h-2 overflow-hidden rounded-full bg-muted">
                    <i className={fill} style={{ width: `${(share * 100).toFixed(2)}%` }} />
                  </span>
                )}
                {value}
              </li>
            );
          }
          return (
            <li key={`${bar.label}:${index}`} className="flex min-w-0 flex-col gap-1">
              {/* The size of the group belongs to the group, so it follows the label and leaves the value alone at the right end. */}
              <span className="flex items-baseline justify-between gap-3 text-[13px]">
                <span className="min-w-0 text-muted-foreground">
                  {bar.label}
                  {bar.note ? <span className="text-xs whitespace-nowrap text-faint tabular-nums"> · {bar.note}</span> : null}
                </span>
                {value}
              </span>
              {bar.value === null ? (
                // Keeps the rows of measures side by side aligned. An empty track would read as zero.
                <span aria-hidden="true" className="block h-2" />
              ) : (
                <span aria-hidden="true" className="block h-2 overflow-hidden rounded-full bg-muted">
                  <i className={fill} style={{ width: `${(share * 100).toFixed(2)}%` }} />
                </span>
              )}
            </li>
          );
        })}
      </ul>
    </figure>
  );
}

/** Several measures of PairBars side by side, as many in a row as fit. */
export function PairBarsGroup({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("grid grid-cols-[repeat(auto-fit,minmax(min(100%,15rem),1fr))] gap-x-8 gap-y-5", className)}>{children}</div>;
}
