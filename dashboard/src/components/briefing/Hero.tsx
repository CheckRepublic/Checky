import { X } from "lucide-react";
import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { Mascot } from "@/components/Mascot";
import { NoteLink } from "@/components/NoteLink";
import { Segmented } from "@/components/Segmented";
import { brandFocus, shellContainer } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { comparisonLabel, comparisonPhrase, comparisonTitle, dayLabel, type Facts, type TodayBriefing } from "@/lib/today";
import { cn } from "@/lib/utils";

import { tileAnchor } from "./words";

interface HeroProps {
  repo: string;
  facts: Facts;
  briefing: TodayBriefing;
  comparisons: readonly Facts[];
  /** The address of this page for another comparison. */
  hrefFor: (compare: string) => string;
  /** The type of the first tile on the page, or undefined when the page shows no tile. */
  firstTile: string | undefined;
  /** A line between the detail and the button, for example the chip of a filter. */
  children?: ReactNode;
}

/**
 * The mark of the Engineer's module filter, for the hero. The cross clears the filter. The line next to it
 * says what the filter does not touch: Checky's text, which a model wrote for the repository.
 */
export function ModuleChip({ module, clearHref }: { module: string; clearHref: string }) {
  return (
    <p className="flex max-w-full flex-wrap items-center gap-x-3 gap-y-1.5 text-[13px] text-brand-foreground/80">
      <span data-briefing-filter={module} className="inline-flex min-h-8 max-w-full items-center gap-1 rounded-full bg-brand-muted py-0.5 pr-1 pl-3 text-brand-foreground">
        <span className="min-w-0 [overflow-wrap:anywhere]">
          Filtered to <span className="font-mono font-semibold">{module}</span>
        </span>
        <AppLink
          href={clearHref}
          scroll={false}
          aria-label={`Clear the filter ${module}`}
          title="Show the whole repository"
          className={cn("inline-flex size-7 shrink-0 items-center justify-center rounded-full text-brand-foreground hover:bg-brand-muted", brandFocus)}
        >
          <X className="size-4" aria-hidden="true" />
        </AppLink>
      </span>
      <span>Text and numbers are for the whole repository.</span>
    </p>
  );
}

/**
 * What Checky says first, in the header's blue. The section lies on the edges of <main> (the page sets
 * data-shell-wide), and the key figures below hang over its lower edge, which the bottom padding leaves room for.
 */
export function Hero({ repo, facts, briefing, comparisons, hrefFor, firstTile, children }: HeroProps) {
  const day = dayLabel(facts.window.toDate || facts.window.eventsTo);
  const coverage = [
    facts.compared.length > 0 ? `Compared: ${facts.compared.join(", ")}` : "",
    facts.notCovered.length > 0 ? `Not covered: ${facts.notCovered.join(", ")}` : "",
  ].filter(Boolean);
  const action = "bg-cta px-6 text-base font-medium text-brand hover:bg-cta/90 hover:text-brand focus-visible:ring-brand-foreground/60";

  return (
    <section
      data-checky-target="verdict"
      // What Checky says about this box (lib/checkyBoxes.ts): its first lines are the date and the switch, not the news.
      data-checky-say={`This is "Briefing of the day": ${briefing.headline}`}
      className="-mx-4 -mt-6 bg-brand text-brand-foreground sm:-mx-6"
      aria-label="Briefing of the day"
    >
      <div className={cn(shellContainer, "flex items-center gap-6 pt-6 pb-[76px] max-sm:flex-col max-sm:items-start max-sm:gap-4 sm:pt-8 lg:gap-12")}>
        <div className="flex min-w-0 flex-1 flex-col items-start gap-3">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <p className="text-[13px] text-brand-foreground/80">
              {day ? <span className="font-semibold text-brand-foreground">{day}</span> : null}
              {day ? " · " : null}
              {comparisonPhrase(facts)}
            </p>
            {comparisons.length > 1 ? (
              <Segmented
                label="Compare with"
                showLabel={false}
                options={comparisons.map((entry) => ({
                  label: comparisonLabel(entry),
                  href: hrefFor(entry.compare),
                  active: entry.compare === facts.compare,
                  title: comparisonTitle(entry),
                }))}
              />
            ) : null}
          </div>

          <h1 className="max-w-[34ch] text-[26px] leading-[1.18] font-normal tracking-[-0.01em] [overflow-wrap:anywhere] sm:text-[32px] lg:text-[38px]">
            {briefing.headline}
          </h1>
          {briefing.detail ? <p className="max-w-[68ch] text-base text-brand-foreground/90 sm:text-lg">{briefing.detail}</p> : null}
          {children}

          {/* With Checky on the page the button starts his walk through the boxes below (data-checky-show,
              useCheckyTour); without him it stays a link. */}
          <Button asChild size="lg" className={cn("mt-1", action)}>
            {firstTile ? (
              <a href={`#${tileAnchor(firstTile)}`} data-checky-show="">
                Show me
              </a>
            ) : (
              <AppLink href={`/${repo}/adrs`} data-checky-show="">
                Show me
              </AppLink>
            )}
          </Button>

          {coverage.length > 0 ? <p className="max-w-[90ch] text-xs text-brand-foreground/70">{coverage.join(" · ")}</p> : null}
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-brand-foreground/70">
            <Badge variant="llm" className="gap-1 pl-0.5" title="Checky wrote this with a model, from measured facts">
              <Mascot still size={18} />
              Checky wrote this from measured facts
            </Badge>
            <NoteLink
              repo={repo}
              id={briefing.note.id}
              className="text-brand-foreground/80 underline hover:text-brand-foreground"
              title="Open the note of this briefing with its sources"
            >
              Source note
            </NoteLink>
          </p>
        </div>

        {/* The companion finds Checky's place and mood through these two attributes. */}
        <div
          data-checky-perch
          data-checky-mood={briefing.mood}
          title={briefing.moodReason || undefined}
          className="shrink-0 max-sm:order-first [&>span]:size-[88px]! sm:[&>span]:size-[132px]! lg:[&>span]:size-[168px]!"
        >
          <Mascot mood={briefing.mood} size={168} label={`Checky, ${briefing.mood}`} />
        </div>
      </div>
    </section>
  );
}
