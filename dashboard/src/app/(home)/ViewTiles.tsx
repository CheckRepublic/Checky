import {
  ActivityIcon,
  Building2Icon,
  CalendarClockIcon,
  ClipboardListIcon,
  GitCompareIcon,
  ListChecksIcon,
  MessageCircleQuestionIcon,
  NetworkIcon,
  ScaleIcon,
  TagsIcon,
  type LucideIcon,
} from "lucide-react";

import { AppLink } from "@/components/AppLink";
import { shellContainer } from "@/components/shell";
import type { NavLink } from "@/lib/nav";
import { cn } from "@/lib/utils";

// Own map so the tiles do not depend on what nav.ts carries; an unknown id falls back to a neutral icon.
const ICONS: Record<string, LucideIcon> = {
  briefing: ClipboardListIcon,
  findings: ListChecksIcon,
  drift: GitCompareIcon,
  map: NetworkIcon,
  adrs: ScaleIcon,
  ask: MessageCircleQuestionIcon,
  topics: TagsIcon,
  bonus: CalendarClockIcon,
  runs: ActivityIcon,
  overview: Building2Icon,
};

/**
 * Square tiles in the style of Check24's "Beliebteste Vergleiche": one per view of the repository (or
 * org) the hero search starts on, as nav.ts lists them for it.
 */
export function ViewTiles({ displayName, links }: { displayName: string; links: readonly NavLink[] }) {
  if (links.length === 0) return null;

  return (
    <section className={cn(shellContainer, "mt-12 flex flex-col gap-5")} aria-labelledby="views-heading">
      <h2 id="views-heading" className="text-[22px] leading-tight font-semibold sm:text-2xl">
        Start with a view of {displayName}
      </h2>
      <ul className="grid grid-cols-3 gap-3 sm:gap-4 md:grid-cols-9">
        {links.map((link) => {
          const Icon = ICONS[link.id] ?? ListChecksIcon;
          return (
            <li key={link.id}>
              <AppLink
                href={link.href}
                className="flex aspect-square w-full flex-col items-center justify-center gap-2 rounded-[10px] bg-muted p-2 text-center text-sm leading-tight text-foreground no-underline transition-colors hover:bg-surface-hover hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              >
                <Icon className="size-8 stroke-[1.5] sm:size-11" aria-hidden="true" />
                <span className="min-w-0 break-words">{link.label}</span>
              </AppLink>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
