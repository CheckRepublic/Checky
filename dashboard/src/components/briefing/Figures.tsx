import type { CSSProperties } from "react";

import { figureSources } from "@/lib/checkySources";
import type { Figure } from "@/lib/today";
import { cn } from "@/lib/utils";

import { Spark } from "./Spark";
import { formatCount, usualText } from "./words";

/** One key figure. A figure that was not measured is drawn dashed and shows only why. */
function FigureCard({ figure, index, factsId }: { figure: Figure; index: number; factsId?: string }) {
  const usual = usualText(figure.usual);
  // What Checky reads as notable (docs/adr/0302): a new rule break, or a value marked against its usual one.
  // The hint of the rule breaks names the rules checked, not why the count is marked.
  const newBreaks = figure.id === "rule_breaks" && figure.value !== null && figure.value > 0;
  const delay = { animationDelay: `${index * 60}ms` };
  const frame = "briefing-in flex min-w-0 flex-col gap-1 rounded-lg bg-card px-4 py-3 max-sm:last:odd:col-span-2";

  if (figure.value === null) {
    return (
      <dl className={cn(frame, "border border-dashed border-border-strong")} style={delay}>
        <dt className="text-sm leading-snug text-muted-foreground lg:min-h-[2lh]">{figure.label}</dt>
        <dd className="text-sm text-foreground">{figure.hint || "Not measured"}</dd>
      </dl>
    );
  }

  // Each card is a box of its own, so a drop on "Merged changes" is about that figure and its line, not
  // about the whole row (docs/adr/0301). The tour still takes the row as one box: it walks outer boxes.
  // The card names the measured fact behind its number, so he can say what stands behind it (docs/adr/0324).
  return (
    <dl className={cn(frame, "shadow-card")} style={delay} data-checky-box="" data-checky-title={figure.label} data-checky-sources={factsId ? figureSources(factsId, figure.id) : undefined}>
      <dt className="text-sm leading-snug text-muted-foreground lg:min-h-[2lh]">{figure.label}</dt>
      <dd className="flex flex-wrap items-baseline gap-x-2 text-[26px] leading-tight font-semibold text-chart-1 tabular-nums sm:text-[28px]">
        <span>
          <span data-briefing-count={figure.value} data-checky-tone={newBreaks ? "new" : undefined}>
            {formatCount(figure.value)}
          </span>
          {figure.of !== null ? <span className="text-sm font-medium text-muted-foreground"> of {formatCount(figure.of)}</span> : null}
        </span>
        {usual ? (
          <span
            className={cn("text-[13px]", figure.state === "watch" ? "font-semibold text-warning" : "font-normal text-muted-foreground")}
            title={figure.usual?.basis || undefined}
            data-checky-tone={figure.state === "watch" ? "alert" : undefined}
          >
            {usual}
          </span>
        ) : null}
      </dd>
      {figure.series.length > 1 ? (
        <dd>
          <Spark points={figure.series} label={figure.label} />
        </dd>
      ) : null}
      {/* Without a usual value next to the number, the hint carries the colour of a figure to watch.
          It stands at the lower edge of the card, two lines at most, so the cards of a row end alike. */}
      {figure.hint ? (
        <dd
          title={figure.hint}
          className={cn("mt-auto line-clamp-2 pt-1 text-[13px] leading-snug", figure.state === "watch" && !usual ? "font-semibold text-warning" : "text-muted-foreground")}
          data-checky-tone={figure.state === "watch" && !usual && !newBreaks ? "alert" : undefined}
        >
          {figure.hint}
        </dd>
      ) : null}
    </dl>
  );
}

/**
 * The fixed key figures. The row hangs over the lower edge of the hero, like the search field of the home page.
 * A phone shows two columns, a laptop one column per figure. `factsId` is the note of the facts the figures
 * come from: each card names it as its source for Checky.
 */
export function Figures({ figures, factsId }: { figures: readonly Figure[]; factsId?: string }) {
  if (figures.length === 0) return null;
  return (
    <section
      data-checky-target="figures"
      aria-label="Key figures"
      className="relative -mt-[52px] grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-[repeat(var(--figures),minmax(0,1fr))] lg:gap-4"
      style={{ "--figures": figures.length } as CSSProperties}
    >
      {figures.map((figure, index) => (
        <FigureCard key={figure.id} figure={figure} index={index} factsId={factsId} />
      ))}
    </section>
  );
}
