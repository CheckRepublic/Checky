import { ChevronRight } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";

import { cn } from "@/lib/utils";

interface FoldProps extends Omit<ComponentProps<"details">, "children"> {
  /** The always visible line, for example "Show 4 more excerpts". */
  summary: ReactNode;
  /** Small quiet number after the summary. */
  count?: ReactNode;
  children: ReactNode;
  contentClassName?: string;
  /** "quiet" for a fold inside a row or a dense list, where a blue line per row would be louder than the row. */
  tone?: "link" | "quiet";
}

/**
 * A collapsible section for secondary detail. It is a native <details>, not the Radix Collapsible:
 * it works in server components without JavaScript, its content stays in the server HTML, and
 * browsers open it by themselves when find-in-page or a #hash lands inside it.
 */
export function Fold({ summary, count, children, className, contentClassName, tone = "link", ...rest }: FoldProps) {
  return (
    <details className={cn("group/fold min-w-0", className)} {...rest}>
      <summary
        className={cn(
          "inline-flex w-fit cursor-pointer list-none items-center gap-1 font-medium select-none [&::-webkit-details-marker]:hidden",
          tone === "quiet" ? "text-xs text-muted-foreground hover:text-foreground" : "text-[13px] text-primary hover:text-primary-hover",
        )}
      >
        <ChevronRight className="size-3.5 shrink-0 transition-transform group-open/fold:rotate-90" aria-hidden="true" />
        {summary}
        {count !== undefined && count !== null ? <span className="font-normal text-faint tabular-nums">{count}</span> : null}
      </summary>
      <div className={cn("mt-3 flex min-w-0 flex-col gap-3", contentClassName)}>{children}</div>
    </details>
  );
}
