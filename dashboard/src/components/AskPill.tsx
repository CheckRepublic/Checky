"use client";

import { SearchIcon } from "lucide-react";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/utils";

import { AppLink } from "./AppLink";
import { brandFocus } from "./shell";

/**
 * Looks like a search field but is a link: the question is typed in Checky's bubble, or without the
 * companion on the Ask page, which keeps its own form state. Borderless white field like the one on check24.de; the gold outline is kept for the hero bar and the Ask page.
 */
export function AskPill({ href, repoName }: { href: string; repoName: string }) {
  const active = usePathname() === href;
  const label = `Ask Checky about ${repoName}`;

  return (
    <AppLink
      href={href}
      aria-label={label}
      aria-current={active ? "page" : undefined}
      title={label}
      // With the companion running a click opens his bubble instead (components/checky); without it this stays a link.
      data-checky-ask=""
      className={cn(
        "group flex h-11 max-w-[730px] min-w-0 flex-1 items-center gap-3 rounded-full bg-card pr-5 pl-5 text-base text-muted-foreground no-underline transition-shadow hover:text-muted-foreground hover:shadow-md",
        // Below 900px the field folds into a round icon button.
        "max-[900px]:size-10 max-[900px]:flex-none max-[900px]:justify-center max-[900px]:p-0",
        brandFocus,
      )}
    >
      <span className="truncate max-[900px]:hidden">{label}</span>
      <SearchIcon className="ml-auto size-5 shrink-0 text-muted-foreground transition-colors group-hover:text-primary max-[900px]:m-0 max-[900px]:size-4" aria-hidden="true" />
    </AppLink>
  );
}
