import { X } from "lucide-react";
import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";

import { FilterMenu, type FilterOption } from "./FilterMenu";

export interface ActiveFilter {
  label: string;
  /** The same page without this filter. */
  removeHref: string;
}

export interface FilterGroup {
  param: string;
  label: string;
  tip?: ReactNode;
  value: string;
  options: readonly FilterOption[];
}

interface FilterRowProps {
  active: readonly ActiveFilter[];
  groups: readonly FilterGroup[];
  clearHref: string;
  /** Quiet note at the end of the row, for the order of the list. */
  end?: ReactNode;
}

/** The filters as one row: what is set, as removable chips, then a menu per filter. It wraps on a phone. */
export function FilterRow({ active, groups, clearHref, end }: FilterRowProps) {
  return (
    <div role="search" aria-label="Filters" className="flex flex-wrap items-center gap-2.5">
      {active.length > 0 ? <span className="text-[13px] text-muted-foreground">Showing</span> : null}
      {active.map((filter) => (
        <span key={filter.label} className="inline-flex h-10 max-w-full items-center rounded-full bg-secondary pl-4 text-sm font-semibold text-secondary-foreground">
          <span className="truncate">{filter.label}</span>
          <AppLink
            href={filter.removeHref}
            scroll={false}
            aria-label={`Remove filter: ${filter.label}`}
            className="flex size-10 shrink-0 items-center justify-center rounded-full text-secondary-foreground hover:text-primary"
          >
            <X className="size-4" aria-hidden="true" />
          </AppLink>
        </span>
      ))}
      {groups.map((group) => (
        <FilterMenu key={group.param} label={group.label} tip={group.tip} value={group.value} options={group.options} />
      ))}
      {active.length > 1 ? (
        <AppLink href={clearHref} scroll={false} className="px-1 text-sm text-primary no-underline hover:underline">
          Clear all
        </AppLink>
      ) : null}
      {end ? <div className="ml-auto">{end}</div> : null}
    </div>
  );
}
