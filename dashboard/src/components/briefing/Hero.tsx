import { X } from "lucide-react";
import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { Mascot } from "@/components/Mascot";
import { NoteLink } from "@/components/NoteLink";
import { Segmented } from "@/components/Segmented";
import { brandFocus, shellContainer } from "@/components/shell";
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
 * says what the filter does not touch: the model wrote its text for the repository.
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
  // The model opens its text with what it compared and closes with what it did not look at. Both are fixed
  // facts of every briefing: the line under the text says the second one, so the text keeps only the news.
  const detail = briefing.detail
    .split(/(?<=[.!?])\s+/)
    .filter((sentence) => !/^I compared\b/.test(sentence) && !/\bI did not look\b/.test(sentence))
    .join(" ");
  // The reader chose the period in the row above, so the headline does not open with it: "Since 28 Oct 2026, 16 new
  // dependencies appeared" reads "16 new dependencies appeared".
  const opened = briefing.headline.replace(/^Since [^,:]{1,40}[,:]\s+/, "");
  const headline = opened.charAt(0).toUpperCase() + opened.slice(1);
  const action = "bg-cta px-6 text-base font-medium text-brand hover:bg-cta/90 hover:text-brand focus-visible:ring-brand-foreground/60";

  return (
    <section
      data-checky-target="verdict"
      // What Checky says about this box (lib/checkyBoxes.ts): its first lines are the date and the switch, not the news.
      data-checky-say={`This is "Briefing of the day": ${briefing.headline}`}
      // What stands behind the text (docs/adr/0324): the briefing a model wrote, and the facts it was written from.
      data-checky-sources={`${briefing.note.id} ${facts.note.id}`}
      className="-mx-4 -mt-6 bg-brand text-brand-foreground sm:-mx-6"
      aria-label="Briefing of the day"
    >
      <div className={cn(shellContainer, "flex flex-col gap-3 pt-6 pb-[76px] sm:pt-8")}>
        {/* The day on the left, the choice of the period at the right end of the row. */}
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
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

        <div className="flex items-center gap-6 max-sm:flex-col max-sm:items-start max-sm:gap-4 lg:gap-12">
        <div className="flex min-w-0 flex-1 flex-col items-start gap-3">
          <h1 className="max-w-[34ch] text-[26px] leading-[1.18] font-normal tracking-[-0.01em] [overflow-wrap:anywhere] sm:text-[32px] lg:text-[38px]">
            {headline}
          </h1>
          {detail ? <p className="max-w-[68ch] text-base text-brand-foreground/90 sm:text-lg">{detail}</p> : null}
          {children}

          {/* With Checky on the page the button starts his walk through the boxes below (data-checky-show,
              useCheckyTour); without him it stays a link. */}
          <Button asChild size="lg" className={cn("mt-1", action)}>
            {firstTile ? (
              <a href={`#${tileAnchor(firstTile)}`} data-checky-show="">
                Walk me through this page
              </a>
            ) : (
              <AppLink href={`/${repo}/adrs`} data-checky-show="">
                Walk me through this page
              </AppLink>
            )}
          </Button>

          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-brand-foreground/70">
            {facts.notCovered.length > 0 ? <span>Not covered: {facts.notCovered.join(", ")}</span> : null}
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
      </div>
    </section>
  );
}
