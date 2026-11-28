"use client";

import { CheckIcon, ChevronDownIcon } from "lucide-react";
import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";

export interface FilterOption {
  /** The empty string stands for "all". */
  value: string;
  label: string;
  count: number;
  /** The same page with this option chosen. */
  href: string;
}

interface FilterMenuProps {
  label: string;
  /** One or two sentences on what the filter means, at the top of the menu. */
  tip?: ReactNode;
  /** Current value, the empty string for "all". */
  value: string;
  /** The "all" option first, then the values. */
  options: readonly FilterOption[];
}

/**
 * One filter as a compact menu of links. The filters live in the URL, so every option is a link the server
 * computed, with the count of findings the click will show.
 */
export function FilterMenu({ label, tip, value, options }: FilterMenuProps) {
  const chosen = options.find((option) => option.value === value && value !== "");
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="secondary" className="h-10 gap-2 pr-3 pl-4 text-sm font-normal">
          <span>{label}</span>
          {chosen ? <span className="sr-only">: {chosen.label}</span> : null}
          <ChevronDownIcon aria-hidden="true" className="text-muted-foreground" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-auto max-w-[min(22rem,calc(100vw-2rem))] min-w-56 p-1.5">
        {tip ? (
          <>
            <DropdownMenuLabel className="px-2.5 pt-1.5 pb-2 text-xs font-normal text-muted-foreground">{tip}</DropdownMenuLabel>
            <DropdownMenuSeparator />
          </>
        ) : null}
        {options.map((option) => {
          const selected = option.value === value;
          return (
            <DropdownMenuItem key={option.value || "__all"} asChild className="gap-2.5 px-2.5 py-2">
              <AppLink
                href={option.href}
                scroll={false}
                aria-current={selected ? "true" : undefined}
                className={cn("text-foreground no-underline", option.count === 0 && !selected && "text-muted-foreground")}
              >
                <CheckIcon className={cn("text-primary", !selected && "invisible")} aria-hidden="true" />
                <span className={cn("min-w-0 flex-1 truncate", selected && "font-semibold")} title={option.label}>
                  {option.label}
                </span>
                <span className="pl-3 text-xs text-muted-foreground tabular-nums">{option.count}</span>
              </AppLink>
            </DropdownMenuItem>
          );
        })}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
