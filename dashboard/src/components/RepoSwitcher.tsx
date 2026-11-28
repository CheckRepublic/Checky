"use client";

import { Building2Icon, CheckIcon, FolderGit2Icon, SearchIcon } from "lucide-react";
import { usePathname } from "next/navigation";
import { useRef, useState, type KeyboardEvent } from "react";

import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { orgHref } from "@/lib/links";
import type { OrgRef, RepoRef } from "@/lib/types";
import { cn } from "@/lib/utils";

import { AppLink } from "./AppLink";
import { brandFocus, brandGhost, headerItem } from "./shell";

const slugOf = (github: string | null | undefined): string => (github ?? "").replace(/^https?:\/\/(www\.)?github\.com\//, "");

/** Entries from which the menu gets a filter field. */
const FILTER_FROM = 8;

const STATE_TEXT = { failed: "analysis failed", missing: "not analysed yet" } as const;

function Entry({ href, title, subtitle, muted, selected, icon }: { href: string; title: string; subtitle?: string; muted?: boolean; selected: boolean; icon?: "org" }) {
  return (
    <DropdownMenuItem asChild className="items-start gap-2.5 px-2.5 py-2">
      <AppLink href={href} aria-current={selected ? "page" : undefined} className="text-foreground no-underline">
        {icon === "org" && !selected ? (
          <Building2Icon className="mt-0.5 text-muted-foreground" aria-hidden="true" />
        ) : (
          <CheckIcon className={cn("mt-0.5 text-primary", !selected && "invisible")} aria-hidden="true" />
        )}
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className={cn("font-medium", selected && "font-semibold", muted && "text-muted-foreground")}>{title}</span>
          {subtitle ? <span className={cn("truncate text-xs text-muted-foreground", muted && "italic")}>{subtitle}</span> : null}
        </span>
      </AppLink>
    </DropdownMenuItem>
  );
}

interface RepoSwitcherProps {
  repos: readonly RepoRef[];
  orgs?: readonly OrgRef[];
  current?: string;
  currentOrg?: string;
  /** The view paths each repo with data has ("", "/findings", "/map" ...), as nav.ts decides them. */
  views?: Readonly<Record<string, readonly string[]>>;
  /** Repos without data, and why. */
  states?: Readonly<Record<string, "failed" | "missing">>;
}

/**
 * The current repository (or org) as a header item; the menu lists every repository. Repos of an org are
 * grouped under it with an "All of <org>" entry first. A repo in two orgs is listed in both. Repos in no
 * org follow under "Repositories", which is the whole menu for an export without orgs.
 * Switching from one repo to another keeps the view (/a/map to /b/map) when the other repo has it.
 */
export function RepoSwitcher({ repos, orgs = [], current, currentOrg, views = {}, states = {} }: RepoSwitcherProps) {
  const pathname = usePathname();
  const [query, setQuery] = useState("");
  const field = useRef<HTMLInputElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const org = orgs.find((entry) => entry.name === currentOrg);
  const name = current ? (repos.find((entry) => entry.name === current)?.display_name ?? current) : (org?.display_name ?? currentOrg ?? "");
  const known = new Map(repos.map((entry) => [entry.name, entry]));
  const grouped = new Set(orgs.flatMap((entry) => entry.repos));
  const loose = repos.filter((entry) => !grouped.has(entry.name));
  const count = orgs.length + orgs.reduce((sum, entry) => sum + entry.repos.filter((member) => known.has(member)).length, 0) + loose.length;
  const filtering = count > FILTER_FROM;
  const needle = query.trim().toLowerCase();
  const matches = (...texts: (string | null | undefined)[]) => needle === "" || texts.some((text) => (text ?? "").toLowerCase().includes(needle));

  // Only the first segment below the repo counts: a module or a finding id of one repo means nothing in another.
  const view = current ? (pathname.split("/")[2] ?? "") : "";
  const hrefOf = (repo: string) => {
    const path = view ? `/${view}` : "";
    return path && (views[repo] ?? []).includes(path) ? `/${repo}${path}` : `/${repo}`;
  };

  const repoEntry = (entry: RepoRef, key: string) => {
    const state = states[entry.name];
    return (
      <Entry
        key={key}
        href={hrefOf(entry.name)}
        title={entry.display_name}
        subtitle={state ? STATE_TEXT[state] : slugOf(entry.github) || undefined}
        muted={state !== undefined}
        selected={entry.name === current}
      />
    );
  };

  const orgGroups = orgs
    .map((entry) => ({
      entry,
      showOrg: matches(entry.display_name, entry.name, `All of ${entry.display_name}`),
      members: entry.repos.flatMap((member) => {
        const repo = known.get(member);
        return repo && matches(repo.display_name, repo.name, repo.github) ? [repo] : [];
      }),
    }))
    .filter((group) => group.showOrg || group.members.length > 0);
  const looseShown = loose.filter((entry) => matches(entry.display_name, entry.name, entry.github));

  // The field keeps its own keys: the menu would take a letter as a jump to the next entry with it.
  // Down moves into the list, where the arrow keys of the menu work as usual.
  const onFieldKey = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      content.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
      return;
    }
    if (event.key !== "Escape" && event.key !== "Tab") event.stopPropagation();
  };

  return (
    <DropdownMenu
      onOpenChange={(open) => {
        if (!open) setQuery("");
        // The menu moves focus to itself when it opens; the field takes it over a frame later.
        else if (filtering) setTimeout(() => field.current?.focus(), 30);
      }}
    >
      <DropdownMenuTrigger
        aria-label={`${current ? "Repository" : "Organisation"}: ${name}. Switch repository or organisation`}
        title="Switch repository or organisation"
        className={cn(headerItem, brandGhost, brandFocus)}
      >
        {current ? <FolderGit2Icon aria-hidden="true" /> : <Building2Icon aria-hidden="true" />}
        <span className="max-w-36 truncate max-sm:sr-only lg:max-w-48" title={name}>
          {name}
        </span>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        ref={content}
        align="end"
        className="max-h-[min(32rem,calc(100vh-6rem))] w-auto max-w-[min(24rem,calc(100vw-2rem))] min-w-64 p-1.5"
      >
        {filtering ? (
          <div className="sticky -top-1.5 z-10 -mx-1.5 -mt-1.5 mb-1 border-b border-border bg-popover p-1.5">
            <label className="flex items-center gap-2 rounded-md border border-input px-2.5 focus-within:border-ring focus-within:ring-2 focus-within:ring-ring/30">
              <SearchIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
              <span className="sr-only">Filter repositories</span>
              <input
                ref={field}
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                onKeyDown={onFieldKey}
                placeholder="Filter repositories"
                autoComplete="off"
                className="h-9 w-full min-w-0 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
              />
            </label>
          </div>
        ) : null}
        {orgGroups.map(({ entry, showOrg, members }, index) => (
          <DropdownMenuGroup key={`org:${entry.name}`}>
            {index > 0 ? <DropdownMenuSeparator /> : null}
            <DropdownMenuLabel className="px-2.5 pt-1.5 pb-1 text-xs font-normal">{entry.display_name}</DropdownMenuLabel>
            {showOrg ? (
              <Entry
                href={orgHref(entry.name)}
                title={`All of ${entry.display_name}`}
                subtitle={`${entry.repos.length} ${entry.repos.length === 1 ? "repository" : "repositories"}`}
                selected={!current && entry.name === currentOrg}
                icon="org"
              />
            ) : null}
            {members.map((repo) => repoEntry(repo, `${entry.name}:${repo.name}`))}
          </DropdownMenuGroup>
        ))}
        {looseShown.length > 0 ? (
          <DropdownMenuGroup>
            {orgGroups.length > 0 ? <DropdownMenuSeparator /> : null}
            <DropdownMenuLabel className="px-2.5 pt-1.5 pb-1 text-xs font-normal">{orgs.length > 0 ? "Other repositories" : "Repositories"}</DropdownMenuLabel>
            {looseShown.map((entry) => repoEntry(entry, entry.name))}
          </DropdownMenuGroup>
        ) : null}
        {orgGroups.length === 0 && looseShown.length === 0 ? <p className="px-2.5 py-2 text-sm text-muted-foreground">No repository matches &quot;{query.trim()}&quot;.</p> : null}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
