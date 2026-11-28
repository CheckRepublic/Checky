"use client";

import { ChevronDownIcon, ClockIcon, GitBranchIcon } from "lucide-react";
import { useState } from "react";

import { AppLink } from "@/components/AppLink";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";

export interface HeroRepo {
  name: string;
  displayName: string;
  /** "owner/name" on GitHub, empty when the export does not say. */
  slug: string;
  /** Dates of the first and the newest key snapshot, already formatted. One entry for a single snapshot. */
  dates: string[];
}

const segment = "flex min-w-0 items-center gap-3.5 px-5 md:px-6";
const segmentIcon = "size-5 shrink-0 text-muted-foreground";

/**
 * Styled like Check24's search form, but it only picks among repositories that are already
 * analysed: the dashboard reads an export and cannot analyse a new URL.
 */
export function HeroSearch({ repos, action }: { repos: readonly HeroRepo[]; action: string }) {
  const [chosen, setChosen] = useState(repos[0]?.name ?? "");
  const repo = repos.find((entry) => entry.name === chosen) ?? repos[0];
  if (!repo) return null;

  const [first, last] = repo.dates;

  return (
    <div
      className={cn(
        "flex flex-col overflow-hidden rounded-3xl border-[3px] border-cta bg-card text-foreground shadow-lg",
        "md:h-[66px] md:flex-row md:items-center md:rounded-full md:p-1",
      )}
    >
      <DropdownMenu>
        <DropdownMenuTrigger
          aria-label={`Repository: ${repo.displayName}. Choose another repository`}
          className={cn(
            segment,
            "h-[68px] shrink-0 text-left transition-colors outline-none hover:bg-surface-hover focus-visible:bg-surface-hover focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset aria-expanded:bg-surface-hover",
            "md:h-full md:flex-1 md:rounded-full lg:flex-[1.25]",
          )}
        >
          <GitBranchIcon className={segmentIcon} aria-hidden="true" />
          <span className="flex min-w-0 flex-1 flex-col gap-0.5">
            <span className="truncate font-mono text-base text-muted-foreground">{repo.slug || repo.name}</span>
            <span className="truncate text-base leading-tight">{repo.displayName}</span>
          </span>
          <ChevronDownIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-auto min-w-72 p-1.5">
          <DropdownMenuLabel className="px-2.5 pt-1.5 pb-1 text-xs font-normal">Analysed repositories</DropdownMenuLabel>
          <DropdownMenuRadioGroup value={repo.name} onValueChange={setChosen}>
            {repos.map((entry) => (
              <DropdownMenuRadioItem key={entry.name} value={entry.name} className="py-2 pr-9 pl-2.5">
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className="font-medium">{entry.displayName}</span>
                  {entry.slug ? <span className="truncate font-mono text-xs text-muted-foreground">{entry.slug}</span> : null}
                </span>
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
        </DropdownMenuContent>
      </DropdownMenu>

      <span aria-hidden="true" className="mx-5 h-px shrink-0 bg-border md:mx-0 md:h-9 md:w-px" />

      <div className={cn(segment, "h-[68px] md:h-full md:flex-none lg:flex-1")}>
        <ClockIcon className={segmentIcon} aria-hidden="true" />
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="truncate text-base text-muted-foreground">{last ? "Compare two snapshots" : "Snapshot"}</span>
          <span className="truncate text-base leading-tight">{first ? (last ? `${first} and ${last}` : first) : "No snapshot yet"}</span>
        </span>
      </div>

      <div className="p-3 pt-1 md:p-0">
        <Button asChild size="lg" className="h-[50px] w-full px-7 text-lg font-normal md:w-auto md:min-w-[180px]">
          <AppLink href={`/${repo.name}`}>{action}</AppLink>
        </Button>
      </div>
    </div>
  );
}
