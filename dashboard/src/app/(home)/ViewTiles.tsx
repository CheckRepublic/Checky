import type { CSSProperties } from "react";
import { ActivityIcon, CalendarClockIcon, ChartColumnIcon, ClipboardListIcon, GitCompareIcon, ListChecksIcon, NetworkIcon, ScaleIcon, UsersIcon, type LucideIcon } from "lucide-react";

import { AppLink } from "@/components/AppLink";
import { shellContainer } from "@/components/shell";
import { sectionTitle } from "@/components/type";
import { navFor } from "@/lib/nav";
import type { Persona } from "@/lib/persona";
import { cn } from "@/lib/utils";

// Own map so the tiles do not depend on what nav.ts carries; an unknown id falls back to a neutral icon.
const ICONS: Record<string, LucideIcon> = {
  briefing: ClipboardListIcon,
  findings: ListChecksIcon,
  drift: GitCompareIcon,
  map: NetworkIcon,
  adrs: ScaleIcon,
  insights: ChartColumnIcon,
  bonus: CalendarClockIcon,
  team: UsersIcon,
  runs: ActivityIcon,
};

/** Square tiles in the style of Check24's "Beliebteste Vergleiche": one per view of the repository that has data. */
export function ViewTiles({ repo, displayName, kinds, persona }: { repo: string; displayName: string; kinds: Record<string, number>; persona: Persona }) {
  // Like the chips of the header, without the link marked `search` (Questions): one asks Checky himself.
  const links = navFor(repo, kinds, persona).filter((link) => !link.search);
  if (links.length === 0) return null;

  return (
    <section className={cn(shellContainer, "mt-12 flex flex-col gap-5")} aria-labelledby="views-heading">
      <h2 id="views-heading" className={sectionTitle}>
        Start with a view of {displayName}
      </h2>
      {/* From md on, one row: as many columns as tiles, at least eight so that a few tiles do not grow large. */}
      <ul
        className="grid grid-cols-3 gap-3 sm:gap-4 md:grid-cols-[repeat(var(--tiles),minmax(0,1fr))]"
        style={{ "--tiles": Math.max(links.length, 8) } as CSSProperties}
      >
        {links.map((link) => {
          const Icon = ICONS[link.id] ?? ListChecksIcon;
          return (
            <li key={link.id}>
              <AppLink
                href={link.href}
                className="flex aspect-square w-full flex-col items-center justify-center gap-2 rounded-lg bg-muted p-2 text-center text-sm leading-tight text-foreground no-underline transition-colors hover:bg-surface-hover hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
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
