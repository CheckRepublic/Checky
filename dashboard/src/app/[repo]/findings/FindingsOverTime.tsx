import type { CSSProperties } from "react";

import { AppLink } from "@/components/AppLink";
import { DataTable, type Column } from "@/components/DataTable";
import { Fold } from "@/components/Fold";
import { Panel } from "@/components/Panel";
import { cardCaption } from "@/components/type";
import { OTHER, type Bar, type DetectorRow, type FindingsOverTime as Chart } from "@/lib/findingsOverTime";
import { cn } from "@/lib/utils";

// Navy first, as every data mark; then green and yellow, and grey for the smaller detectors. No blue: blue is interactive.
const FILL = ["bg-chart-1", "bg-chart-4", "bg-chart-3"] as const;
const OTHER_FILL = "bg-chart-5";
/** Stripes in the card colour over a segment whose count sits at the cap of its detector. */
const HATCH: CSSProperties = { backgroundImage: "repeating-linear-gradient(135deg, transparent 0 3px, var(--card) 3px 5px)" };
/** Height of the tallest bar, in px. The total sits above it. */
const PLOT = 150;

interface FindingsOverTimeProps {
  chart: Chart;
  /** The findings page for a snapshot label. */
  hrefFor: (label: string) => string;
}

/** One stacked bar per key snapshot with ranked findings, split by detector, oldest first. */
export function FindingsOverTime({ chart, hrefFor }: FindingsOverTimeProps) {
  const { bars, series, rows, cappedNote, label, data } = chart;
  const fillOf = (id: string) => (id === OTHER ? OTHER_FILL : (FILL[series.find((entry) => entry.id === id)?.index ?? 0] ?? OTHER_FILL));
  const nameOf = (id: string) => series.find((entry) => entry.id === id)?.name ?? id;
  const max = Math.max(1, ...bars.map((bar) => bar.total));
  const columns = { gridTemplateColumns: `repeat(${bars.length}, minmax(0, 1fr))` };
  const unlinked = bars.some((bar) => !bar.linked);
  const caption = [
    "Ranked findings of each key snapshot, split by the detector that found them. A bar opens the findings of its snapshot.",
    cappedNote ? `A striped part holds a count at the cap of its detector (${cappedNote}), so that count is a lower bound.` : "",
    unlinked ? "A bar without a link is a snapshot this page does not list." : "",
  ]
    .filter(Boolean)
    .join(" ");
  const tip = (bar: Bar) =>
    [`${bar.name}${bar.time ? ` ${bar.time}` : ""}, snapshot ${bar.label}: ${bar.total} ranked`, ...bar.segments.map((segment) => `${nameOf(segment.series)} ${segment.capped ? "at least " : ""}${segment.count}`)].join("\n");

  const tableColumns: Column<DetectorRow>[] = [
    { id: "detector", header: "Detector", nowrap: true, cell: (row) => row.name },
    ...bars.map(
      (bar, at): Column<DetectorRow> => ({
        id: bar.frame,
        header: (
          <span className="flex flex-col items-end">
            <span>{bar.name}</span>
            {bar.time ? <span className="text-xs font-normal text-muted-foreground">{bar.time}</span> : null}
          </span>
        ),
        numeric: true,
        cell: (row) => (row.counts[at] === 0 ? <span className="text-faint">0</span> : row.capped[at] ? `${row.counts[at]} or more` : String(row.counts[at])),
      }),
    ),
  ];

  return (
    <Panel title="Findings over time">
      <p className={cn(cardCaption, "max-w-[62ch]")}>{caption}</p>
      <ul aria-label="Detectors" className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        {series.map((entry) => (
          <li key={entry.id} className="inline-flex items-center gap-1.5">
            <span aria-hidden="true" className={cn("size-2.5 rounded-[2px]", fillOf(entry.id))} />
            {entry.name}
          </li>
        ))}
        {cappedNote ? (
          <li className="inline-flex items-center gap-1.5">
            <span aria-hidden="true" className="size-2.5 rounded-[2px] bg-chart-1" style={HATCH} />
            At the cap: at least this many
          </li>
        ) : null}
      </ul>

      <figure className="m-0 flex min-w-0 flex-col" data-checky-data={data}>
        <div role="img" aria-label={label} className="grid items-end gap-2 sm:gap-4" style={{ ...columns, height: PLOT + 22 }}>
          {bars.map((bar) => (
            <div key={bar.frame} aria-hidden="true" className="flex h-full min-w-0 flex-col items-center justify-end">
              <span className={cn("mb-1 text-xs tabular-nums", bar.current ? "font-semibold text-foreground" : "text-muted-foreground")}>{bar.total}</span>
              <div className="flex w-full max-w-12 flex-col-reverse overflow-hidden rounded-t-[3px]" style={{ height: Math.max(1, Math.round((bar.total / max) * PLOT)) }}>
                {bar.segments.map((segment) => (
                  <div
                    key={segment.series}
                    className={cn("w-full border-t border-card first:border-t-0", fillOf(segment.series))}
                    style={{ height: `${(segment.count / bar.total) * 100}%`, ...(segment.capped ? HATCH : {}) }}
                  />
                ))}
              </div>
            </div>
          ))}
        </div>
        <nav aria-label="Findings of a snapshot" className="grid gap-2 border-t border-border pt-1.5 sm:gap-4" style={columns}>
          {bars.map((bar) => {
            const text = (
              <>
                <span className={cn("block [overflow-wrap:anywhere]", bar.current && "font-semibold text-foreground")}>{bar.name}</span>
                {bar.time ? <span className="block text-faint">{bar.time}</span> : null}
              </>
            );
            const body = "relative block min-w-0 text-center text-[11px] leading-tight text-muted-foreground tabular-nums";
            return bar.linked ? (
              <AppLink
                key={bar.frame}
                href={hrefFor(bar.label)}
                scroll={false}
                aria-current={bar.current ? "true" : undefined}
                aria-label={`${bar.name}${bar.time ? ` ${bar.time}` : ""}: ${bar.total} ranked findings. Show the findings of this snapshot.`}
                title={tip(bar)}
                // The link also covers its bar above it, so the whole column opens the snapshot.
                className={cn(body, "rounded-sm no-underline hover:text-primary before:absolute before:inset-x-0 before:bottom-full before:h-[var(--plot)] before:content-['']")}
                style={{ "--plot": `${PLOT + 28}px` } as CSSProperties}
              >
                {text}
              </AppLink>
            ) : (
              <span key={bar.frame} title={tip(bar)} className={body}>
                {text}
              </span>
            );
          })}
        </nav>
      </figure>

      <Fold summary="Counts per detector" tone="quiet">
        <DataTable columns={tableColumns} rows={rows} rowKey={(row) => row.detector} />
      </Fold>
    </Panel>
  );
}
