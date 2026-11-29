"use client";

import { ActivityIcon, BookOpenTextIcon, CalendarRangeIcon, ChartColumnIcon, GitCompareArrowsIcon, MapIcon, MessageCircleQuestionIcon, ScrollTextIcon, TriangleAlertIcon, UsersIcon, type LucideIcon } from "lucide-react";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef } from "react";

import { isNavActive, shownTo, type NavIconId, type NavLink } from "@/lib/nav";
import { DEFAULT_PERSONA, PERSONA_PARAM, parsePersona, type Persona } from "@/lib/persona";
import { cn } from "@/lib/utils";

import { AppLink } from "./AppLink";
import { brandFocus } from "./shell";

interface MainNavProps {
  /** Path of the repo start page, "/<repo>". */
  root: string;
  /** Links from lib/nav.ts, already filtered by the data. The questions get no chip: one asks Checky, and his chip "History" opens his desk with them. */
  links: readonly NavLink[];
}

// Icons stay on this side of the boundary: NavLink carries only the id, a component function cannot be passed from the server TopBar.
const ICONS: Record<NavIconId, LucideIcon> = {
  briefing: BookOpenTextIcon,
  insights: ChartColumnIcon,
  findings: TriangleAlertIcon,
  drift: GitCompareArrowsIcon,
  map: MapIcon,
  adrs: ScrollTextIcon,
  ask: MessageCircleQuestionIcon,
  bonus: CalendarRangeIcon,
  team: UsersIcon,
  runs: ActivityIcon,
};

// Both states carry a 1px border, so the active chip does not shift its neighbours.
const chip =
  "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-[20px] border px-2.5 py-1 text-base font-normal whitespace-nowrap no-underline transition-colors [&_svg]:size-[18px] [&_svg]:shrink-0";
const idle = "border-transparent text-brand-foreground hover:bg-brand-foreground/10 hover:text-brand-foreground";
const current = "border-brand-foreground bg-brand-foreground/15 text-brand-foreground hover:text-brand-foreground";

/** Second header row: every view of one repo as a chip, the open one in a translucent pill. */
export function MainNav(props: MainNavProps) {
  return (
    <Suspense fallback={<Chips {...props} persona={DEFAULT_PERSONA} />}>
      <LiveChips {...props} />
    </Suspense>
  );
}

// The role is a search param, which the server TopBar does not see: the links of other roles are dropped here.
function LiveChips(props: MainNavProps) {
  return <Chips {...props} persona={parsePersona(useSearchParams().get(PERSONA_PARAM))} />;
}

function Chips({ root, links, persona }: MainNavProps & { persona: Persona }) {
  const pathname = usePathname();
  const navRef = useRef<HTMLElement>(null);

  // On a narrow screen the row scrolls sideways; keep the current view in sight instead of cut off at the edge.
  useEffect(() => {
    navRef.current?.querySelector<HTMLElement>("[aria-current=page]")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [pathname]);

  return (
    <nav ref={navRef} aria-label="Views" className="flex w-max items-center gap-2">
      {links
        .filter((link) => !link.search && shownTo(link, persona))
        .map((link) => {
          const Icon = ICONS[link.icon];
          const active = isNavActive(pathname, root, link.href);
          return (
            <AppLink
              key={link.id}
              href={link.href}
              className={cn(chip, brandFocus, active ? current : idle)}
              aria-current={active ? "page" : undefined}
              data-checky-nav={link.id}
            >
              <Icon aria-hidden="true" />
              {link.label}
            </AppLink>
          );
        })}
    </nav>
  );
}
