"use client";

import { Building2Icon, ChevronDownIcon, GitBranchIcon } from "lucide-react";
import { useState } from "react";

import { AppLink } from "@/components/AppLink";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { orgHref } from "@/lib/links";
import { cn } from "@/lib/utils";

export interface HeroRepo {
  name: string;
  displayName: string;
  /** "owner/name" on GitHub, empty when the export does not say. */
  slug: string;
}

export interface HeroOrg {
  name: string;
  displayName: string;
  repos: number;
}

// Orgs and repos share one radio group, and an org may carry the name of a repo.
const ORG = "org:";
const REPO = "repo:";

const segment = "flex min-w-0 items-center gap-3.5 px-5 md:px-6";
const segmentIcon = "size-5 shrink-0 text-muted-foreground";

/**
 * Styled like Check24's search form, but it only picks among repositories that are already
 * analysed: the dashboard reads an export and cannot analyse a new URL. Orgs come first as their own
 * group, and the first org is the start when there is one, as on the page below.
 */
export function HeroSearch({ repos, orgs = [], action }: { repos: readonly HeroRepo[]; orgs?: readonly HeroOrg[]; action: string }) {
  const first = orgs[0] ? `${ORG}${orgs[0].name}` : repos[0] ? `${REPO}${repos[0].name}` : "";
  const [chosen, setChosen] = useState(first);
  const org = chosen.startsWith(ORG) ? orgs.find((entry) => `${ORG}${entry.name}` === chosen) : undefined;
  const repo = org ? undefined : (repos.find((entry) => `${REPO}${entry.name}` === chosen) ?? repos[0]);
  if (!org && !repo) return null;
  const value = org ? `${ORG}${org.name}` : `${REPO}${repo!.name}`;
  const top = org ? `${org.repos} ${org.repos === 1 ? "repository" : "repositories"}` : repo!.slug || repo!.name;
  const title = org ? `All of ${org.displayName}` : repo!.displayName;
  const Icon = org ? Building2Icon : GitBranchIcon;

  return (
    <div
      className={cn(
        "flex flex-col overflow-hidden rounded-3xl border-[3px] border-cta bg-card text-foreground shadow-lg",
        "md:h-[66px] md:mx-auto md:max-w-3xl md:flex-row md:items-center md:rounded-full md:p-1",
      )}
    >
      <DropdownMenu>
        <DropdownMenuTrigger
          aria-label={`${org ? "Organisation" : "Repository"}: ${title}. Choose another repository or organisation`}
          className={cn(
            segment,
            "h-[68px] shrink-0 text-left transition-colors outline-none hover:bg-surface-hover focus-visible:bg-surface-hover focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset aria-expanded:bg-surface-hover",
            "md:h-full md:flex-1 md:rounded-full lg:flex-[1.25]",
          )}
        >
          <Icon className={segmentIcon} aria-hidden="true" />
          <span className="flex min-w-0 flex-1 flex-col gap-0.5">
            <span className={cn("truncate text-base text-muted-foreground", !org && "font-mono")}>{top}</span>
            <span className="truncate text-base leading-tight">{title}</span>
          </span>
          <ChevronDownIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="max-h-[min(28rem,calc(100vh-8rem))] p-1.5">
          <DropdownMenuRadioGroup value={value} onValueChange={setChosen}>
            {orgs.length > 0 ? (
              <>
                <DropdownMenuLabel className="px-2.5 pt-1.5 pb-1 text-xs font-normal">Organisations</DropdownMenuLabel>
                {orgs.map((entry) => (
                  <DropdownMenuRadioItem key={`org:${entry.name}`} value={`${ORG}${entry.name}`} className="py-2 pr-9 pl-2.5">
                    <span className="flex min-w-0 flex-col gap-0.5">
                      <span className="font-medium">All of {entry.displayName}</span>
                      <span className="truncate text-xs text-muted-foreground">
                        {entry.repos} {entry.repos === 1 ? "repository" : "repositories"}
                      </span>
                    </span>
                  </DropdownMenuRadioItem>
                ))}
                <DropdownMenuSeparator />
              </>
            ) : null}
            <DropdownMenuLabel className="px-2.5 pt-1.5 pb-1 text-xs font-normal">Analysed repositories</DropdownMenuLabel>
            {repos.map((entry) => (
              <DropdownMenuRadioItem key={entry.name} value={`${REPO}${entry.name}`} className="py-2 pr-9 pl-2.5">
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className="font-medium">{entry.displayName}</span>
                  {entry.slug ? <span className="truncate font-mono text-xs text-muted-foreground">{entry.slug}</span> : null}
                </span>
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
        </DropdownMenuContent>
      </DropdownMenu>

      <div className="p-3 pt-1 md:p-0">
        <Button asChild size="lg" className="h-[50px] w-full px-7 text-lg font-normal md:w-auto md:min-w-[180px]">
          <AppLink href={org ? orgHref(org.name) : `/${repo!.name}`}>{action}</AppLink>
        </Button>
      </div>
    </div>
  );
}
