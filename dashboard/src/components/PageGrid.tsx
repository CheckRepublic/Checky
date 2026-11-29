import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

/**
 * Twelve-column grid for the panels of a page. A child picks its width with `lg:col-span-*`
 * (Panel does that through `span`); a child without any col-span class takes the full row.
 */
export function PageGrid({ className, ...rest }: ComponentProps<"div">) {
  return (
    <div
      className={cn(
        "grid grid-cols-12 items-start gap-4 lg:gap-5 *:min-w-0 [&>*:not([class*='col-span'])]:col-span-12",
        className,
      )}
      {...rest}
    />
  );
}

/**
 * The sections of a page below each other, with the same step as the rows of PageGrid, so a page that
 * mixes both keeps one rhythm. Every page root uses one of the two.
 */
export function PageStack({ className, ...rest }: ComponentProps<"div">) {
  return <div className={cn("flex min-w-0 flex-col gap-4 lg:gap-5", className)} {...rest} />;
}
