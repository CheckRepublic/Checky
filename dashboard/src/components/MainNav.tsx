"use client";

import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";

import { isNavActive, type NavLink } from "@/lib/nav";
import { cn } from "@/lib/utils";

import { AppLink } from "./AppLink";
import { brandFocus } from "./shell";

interface MainNavProps {
  /** Path of the repo start page, "/<repo>". */
  root: string;
  /** Links from lib/nav.ts, already filtered by the data. The search link is drawn as the Ask field instead. */
  links: readonly NavLink[];
}

// A fixed border width in both states, so the active chip does not shift its neighbours.
const chip =
  "inline-flex h-8 shrink-0 items-center rounded-full border-[1.5px] px-3.5 text-sm font-semibold whitespace-nowrap no-underline transition-colors";
const idle = "border-brand-foreground/85 text-brand-foreground hover:bg-brand-muted hover:text-brand-foreground";
const current = "border-brand-foreground bg-brand-foreground text-brand hover:bg-brand-foreground hover:text-brand";

/** Second header row: every view of one repo as a chip, the open one filled. */
export function MainNav({ root, links }: MainNavProps) {
  const pathname = usePathname();
  const navRef = useRef<HTMLElement>(null);

  // On a narrow screen the row scrolls sideways; keep the current view in sight instead of cut off at the edge.
  useEffect(() => {
    navRef.current?.querySelector<HTMLElement>("[aria-current=page]")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [pathname]);

  return (
    <nav ref={navRef} aria-label="Views" className="flex w-max items-center gap-2">
      {links
        .filter((link) => !link.search)
        .map((link) => {
          const active = isNavActive(pathname, root, link.href);
          return (
            <AppLink key={link.id} href={link.href} className={cn(chip, brandFocus, active ? current : idle)} aria-current={active ? "page" : undefined}>
              {link.label}
            </AppLink>
          );
        })}
    </nav>
  );
}
