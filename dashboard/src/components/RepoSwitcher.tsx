"use client";

import { CheckIcon, FolderGit2Icon } from "lucide-react";

import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import type { RepoRef } from "@/lib/types";
import { cn } from "@/lib/utils";

import { AppLink } from "./AppLink";
import { brandFocus, brandGhost, headerItem, headerItemLabel } from "./shell";

/** The current repository as a header item; the menu lists every repository. */
export function RepoSwitcher({ repos, current }: { repos: readonly RepoRef[]; current: string }) {
  const name = repos.find((entry) => entry.name === current)?.display_name ?? current;

  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={`Repository: ${name}. Switch repository`}
        title="Switch repository"
        className={cn(headerItem, brandGhost, brandFocus)}
      >
        <FolderGit2Icon aria-hidden="true" />
        <span className={headerItemLabel}>{name}</span>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-auto min-w-64 p-1.5">
        <DropdownMenuLabel className="px-2.5 pt-1.5 pb-1 text-xs font-normal">Repositories</DropdownMenuLabel>
        {repos.map((entry) => {
          const selected = entry.name === current;
          return (
            <DropdownMenuItem key={entry.name} asChild className="items-start gap-2.5 px-2.5 py-2">
              <AppLink href={`/${entry.name}`} aria-current={selected ? "page" : undefined} className="text-foreground no-underline">
                <CheckIcon className={cn("mt-0.5 text-primary", !selected && "invisible")} aria-hidden="true" />
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className={cn("font-medium", selected && "font-semibold")}>{entry.display_name}</span>
                  {entry.github ? <span className="truncate text-xs text-muted-foreground">{entry.github.replace(/^https?:\/\/(www\.)?github\.com\//, "")}</span> : null}
                </span>
              </AppLink>
            </DropdownMenuItem>
          );
        })}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
