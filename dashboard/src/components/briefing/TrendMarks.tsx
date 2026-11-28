import type { CSSProperties } from "react";

import { AppLink } from "@/components/AppLink";
import { noteHref } from "@/components/NoteLink";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { Changepoint } from "@/lib/drift";
import { str } from "@/lib/payload";
import { monthLabel } from "@/lib/today";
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
  /** The title of the changepoint note, for the tooltip. */
  title: string;
  /** The months of the band: "Feb to Mar 2025", "Dec 2025 to Feb 2026", "Mar 2026". */
  span: string;
}

/** "Feb to Mar 2025": the months from one date to another, with the year once when both lie in one year. */
function monthSpan(from: string, to: string): string {
  const start = monthLabel(from);
  const end = monthLabel(to);
  if (start === end) return start;
  const [month, year] = start.split(" ");
  return year === end.split(" ")[1] ? `${month} to ${end}` : `${start} to ${end}`;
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
    return [{ id: mark.note.id, left: share(start), right: share(end), title: str(mark.note.payload.title, mark.note.summary), span: monthSpan(mark.windowFrom, mark.windowTo) }];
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
 * One line of text per band, above the plot: "Restructuring" with its months, as a link to its note. The
 * full title of the note shows on hover and on keyboard focus, and it is the name of the link. A label starts
 * at the left edge of its band. In the right half it ends at the right edge instead, so it has room. Each
 * label has its own line, so two labels never lie on top of each other.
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
        const short = band.span ? `Restructuring, ${band.span}` : "Restructuring";
        return (
          <span
            key={band.id}
            data-trend-band-label=""
            className={cn("absolute block truncate border-border-strong", atEnd ? "border-r pr-1.5 text-right" : "border-l pl-1.5")}
            style={{ top: index * LABEL_ROW, ...place }}
          >
            {/* Grey like its band. The edge with the small line stands exactly over the edge of the band. */}
            <Tooltip>
              <TooltipTrigger asChild>
                <AppLink href={noteHref(repo, band.id)} aria-label={`${short}: ${band.title}`} className="rounded-sm text-muted-foreground no-underline hover:text-primary-hover hover:underline">
                  {short}
                </AppLink>
              </TooltipTrigger>
              <TooltipContent side="top" sideOffset={4} className="block max-w-80 text-left text-[13px] leading-snug font-normal whitespace-normal">
                {band.title}
              </TooltipContent>
            </Tooltip>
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
