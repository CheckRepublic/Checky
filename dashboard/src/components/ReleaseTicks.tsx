import { releaseCaption, releaseTitle, type Release, type ReleaseMark } from "@/lib/releaseMarks";
import { cn } from "@/lib/utils";

interface ReleaseTicksProps {
  marks: readonly ReleaseMark[];
  /** The y of the axis line; the ticks stand on it, `height` units high. */
  base: number;
  height?: number;
}

/**
 * Releases as thin short ticks standing on a time axis, inside an SVG chart. Muted, since about one release a week
 * would crowd the data. Each tick has a wider invisible line around it, so its title shows on hover.
 */
export function ReleaseTicks({ marks, base, height = 6 }: ReleaseTicksProps) {
  if (marks.length === 0) return null;
  return (
    <g data-release-ticks="">
      {marks.map((mark, index) => (
        <g key={`${mark.name}:${mark.time}:${index}`}>
          <line className="stroke-faint/60 [stroke-width:1]" x1={mark.x} x2={mark.x} y1={base - height} y2={base} />
          <line className="stroke-transparent [stroke-width:5]" x1={mark.x} x2={mark.x} y1={base - height - 2} y2={base}>
            <title>{releaseTitle(mark)}</title>
          </line>
        </g>
      ))}
    </g>
  );
}

/** The key of the ticks: one line under a chart, "Ticks: 112 releases since Oct 2024, the newest 10.8 on 24 Nov 2026". */
export function ReleaseLegend({ releases, note, className }: { releases: readonly Release[]; note?: string; className?: string }) {
  const caption = releaseCaption(releases);
  if (!caption) return null;
  return (
    <span className={cn("inline-flex items-center gap-2 text-xs text-muted-foreground", className)}>
      <i className="mx-1 block h-2.5 w-0 border-l border-faint/60" aria-hidden="true" />
      {`${caption}${note ? `, ${note}` : ""}`}
    </span>
  );
}
