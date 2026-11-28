import type { CSSProperties } from "react";

import { NoteLink } from "@/components/NoteLink";
import type { Changepoint } from "@/lib/drift";
import { str } from "@/lib/payload";
import { cn } from "@/lib/utils";

// The marks of the trend tile: the shaded band of each restructuring with its label, the tick of the first
// comparison snapshot, and the values at the two ends of the line. All of it is HTML laid over the plot and
// placed in percent, so the text keeps its size on a phone.

/** Height of one label line above the plot, in px. */
const LABEL_ROW = 18;
/** The plot leaves this much room on each side (the classes left-12, right-12). A label may grow into it. */
const GUTTER = "3rem";

const clamp = (value: number) => Math.min(100, Math.max(0, value));

export interface Band {
  /** Id of the changepoint note. */
  id: string;
  /** Start and end on the time axis, in percent of the plot width. */
  left: number;
  right: number;
  title: string;
}

/**
 * One band per restructuring that lies inside the time of the chart, oldest first. `from` and `to` are the
 * times of the first and the last snapshot. A band that starts before the chart is cut at its edge.
 */
export function restructuringBands(marks: readonly Changepoint[], from: number, to: number): Band[] {
  if (!(to > from)) return [];
  return marks.flatMap((mark) => {
    const start = Date.parse(mark.windowFrom);
    const end = Date.parse(mark.windowTo);
    if (Number.isNaN(start) || Number.isNaN(end) || end < from || start > to) return [];
    const share = (time: number) => clamp(((time - from) / (to - from)) * 100);
    return [{ id: mark.note.id, left: share(start), right: share(end), title: str(mark.note.payload.title, mark.note.summary) }];
  });
}

/** The shaded bands. They go inside the plot, under the line. */
export function Bands({ bands }: { bands: readonly Band[] }) {
  return bands.map((band) => (
    <span
      key={band.id}
      data-trend-band=""
      className="absolute inset-y-0 border-x border-foreground/10 bg-foreground/[0.06]"
      style={{ left: `${band.left}%`, width: `max(3px, ${band.right - band.left}%)` }}
      title={band.title}
    />
  ));
}

/**
 * One line of text per band, above the plot: the title of the restructuring, cut to one line, as a link to
 * its note. A label starts at the left edge of its band. In the right half it ends at the right edge instead,
 * so it has room. Each label has its own line, so two labels never lie on top of each other.
 */
export function BandLabels({ repo, bands }: { repo: string; bands: readonly Band[] }) {
  if (bands.length === 0) return null;
  return (
    <div className="relative mx-12 -mb-2 text-[11px]" style={{ height: bands.length * LABEL_ROW, lineHeight: `${LABEL_ROW}px` }}>
      {bands.map((band, index) => {
        const atEnd = (band.left + band.right) / 2 > 50;
        const place: CSSProperties = atEnd
          ? { right: `${100 - band.right}%`, maxWidth: `calc(${band.right}% + ${GUTTER})` }
          : { left: `${band.left}%`, maxWidth: `calc(${100 - band.left}% + ${GUTTER})` };
        return (
          <span
            key={band.id}
            data-trend-band-label=""
            className={cn("absolute block truncate border-border-strong", atEnd ? "border-r pr-1.5 text-right" : "border-l pl-1.5")}
            style={{ top: index * LABEL_ROW, ...place }}
          >
            {/* Grey like its band. The edge with the small line stands exactly over the edge of the band. */}
            <NoteLink repo={repo} id={band.id} title={band.title} className="text-muted-foreground">
              {band.title}
            </NoteLink>
          </span>
        );
      })}
    </div>
  );
}

/**
 * The tick of the first comparison snapshot ("Feb 2025"). It goes into the row of the year labels and
 * reaches up to the lower edge of the plot. Its label has its own line under the years.
 */
export function BaselineTick({ left, label, title }: { left: number; label: string; title: string }) {
  const side = left < 10 ? "" : left > 90 ? "-translate-x-full" : "-translate-x-1/2";
  return (
    <>
      <span className="absolute -top-6 h-10 border-l border-border-strong" style={{ left: `${left}%` }} />
      <span data-trend-baseline="" className={cn("absolute top-4 font-semibold whitespace-nowrap text-foreground", side)} style={{ left: `${left}%` }} title={title}>
        {label}
      </span>
    </>
  );
}

/**
 * A value at one end of the line, at the height of its point. `start` goes into the column of the axis
 * numbers, left of the plot. `end` goes inside the plot and is written right of the last point.
 */
export function EndValue({ end, top, text, title }: { end: "start" | "end"; top: number; text: string; title: string }) {
  return (
    <span
      data-trend-end={end}
      className={cn("absolute -translate-y-1/2 text-xs font-semibold whitespace-nowrap text-foreground tabular-nums", end === "start" ? "right-0" : "left-full ml-2")}
      style={{ top: `${top}%` }}
      title={title}
    >
      {text}
    </span>
  );
}
