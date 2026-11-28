import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { InfoTip } from "@/components/InfoTip";
import { cn } from "@/lib/utils";

export interface FilterOption {
  /** The empty string stands for "all". */
  value: string;
  label: string;
  count: number;
  /** The same page with this option chosen. */
  href: string;
}

export interface FilterGroup {
  param: string;
  label: string;
  tip?: ReactNode;
  /** Current value, the empty string for "all". */
  value: string;
  /** The "all" option first, then the values. */
  options: readonly FilterOption[];
  /** Options shown before "Show more". Default: all of them. */
  cap?: number;
}

function Option({ option, selected }: { option: FilterOption; selected: boolean }) {
  return (
    <li>
      <AppLink
        href={option.href}
        scroll={false}
        aria-current={selected ? "true" : undefined}
        className={cn(
          "group/opt flex min-h-[34px] items-center gap-2.5 rounded-md py-1 text-base text-foreground no-underline hover:text-primary",
          option.count === 0 && !selected && "text-muted-foreground",
        )}
      >
        {/* A link drawn as a radio: the filters live in the URL, so the server renders every choice. */}
        <span
          aria-hidden="true"
          className={cn(
            "flex size-6 shrink-0 items-center justify-center rounded-full border bg-card transition-colors",
            selected ? "border-primary" : "border-border-strong group-hover/opt:border-primary",
          )}
        >
          {selected ? <span className="size-3 rounded-full bg-primary" /> : null}
        </span>
        <span className={cn("min-w-0 flex-1 truncate", selected && "font-semibold")} title={option.label}>
          {option.label}
        </span>
        <span className="text-sm text-muted-foreground tabular-nums">{option.count}</span>
      </AppLink>
    </li>
  );
}

/**
 * Filters as radio groups of links, styled like the filter column of a Check24 result page.
 * skipTo is the id of the results: every option is a link and so a tab stop, and a keyboard user
 * would otherwise tab through all of them to reach the first result.
 */
export function FilterSidebar({ title, groups, clearHref, skipTo, className }: { title: string; groups: readonly FilterGroup[]; clearHref?: string; skipTo?: string; className?: string }) {
  return (
    <nav aria-label="Filters" className={cn("flex flex-col gap-5 rounded-lg bg-card px-3 pt-3 pb-6 shadow-card", className)}>
      {skipTo ? (
        <a
          href={`#${skipTo}`}
          className="sr-only rounded-md border border-primary bg-card px-3 py-2 text-sm font-medium text-primary no-underline focus:not-sr-only focus:self-start"
        >
          Skip to results
        </a>
      ) : null}
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="text-lg font-semibold">{title}</h2>
        {clearHref ? (
          <AppLink href={clearHref} scroll={false} className="text-sm text-primary no-underline hover:underline">
            Clear all
          </AppLink>
        ) : null}
      </div>
      {groups.map((group) => {
        const cap = group.cap ?? group.options.length;
        const head = group.options.slice(0, cap);
        const rest = group.options.slice(cap);
        const hiddenChoice = rest.some((option) => option.value === group.value);
        return (
          <section key={group.param} aria-label={group.label} className="flex flex-col gap-1">
            <h3 className="flex items-center gap-1 text-sm font-semibold">
              {group.label}
              {group.tip ? <InfoTip label={`About the filter ${group.label}`}>{group.tip}</InfoTip> : null}
            </h3>
            <ul className="m-0 flex list-none flex-col p-0">
              {head.map((option) => (
                <Option key={option.value || "__all"} option={option} selected={option.value === group.value} />
              ))}
            </ul>
            {rest.length > 0 ? (
              // details works without script and keeps the whole list in the server HTML.
              <details open={hiddenChoice} className="group/more">
                <summary className="cursor-pointer list-none py-1 text-sm text-primary hover:underline [&::-webkit-details-marker]:hidden">
                  <span className="group-open/more:hidden">Show {rest.length} more</span>
                  <span className="hidden group-open/more:inline">Show fewer</span>
                </summary>
                <ul className="m-0 flex list-none flex-col p-0">
                  {rest.map((option) => (
                    <Option key={option.value} option={option} selected={option.value === group.value} />
                  ))}
                </ul>
              </details>
            ) : null}
          </section>
        );
      })}
    </nav>
  );
}
