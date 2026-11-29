import type { ComponentProps, ReactNode } from "react";

import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";

import { InfoTip } from "./InfoTip";
import { cardCaption, cardTitle } from "./type";

export type PanelSpan = 3 | 4 | 5 | 6 | 7 | 8 | 9 | 12;

// Spelled out so Tailwind sees every class. Below lg every panel takes the full width.
const SPAN: Record<PanelSpan, string> = {
  3: "lg:col-span-3",
  4: "lg:col-span-4",
  5: "lg:col-span-5",
  6: "lg:col-span-6",
  7: "lg:col-span-7",
  8: "lg:col-span-8",
  9: "lg:col-span-9",
  12: "",
};

interface PanelProps extends Omit<ComponentProps<"div">, "title"> {
  title: ReactNode;
  /** One quiet line under the title. Long explanations belong in `info`. */
  description?: ReactNode;
  /** Same as `description`; `description` wins when both are set. */
  tag?: ReactNode;
  /** Explanation behind an info icon next to the title. */
  info?: ReactNode;
  /** Controls at the right end of the header. */
  actions?: ReactNode;
  /** Columns of the twelve-column page grid from the lg breakpoint on. Default: full width. */
  span?: PanelSpan;
  /** No padding around the content, for tables that reach the panel edge. */
  flush?: boolean;
  /** Classes of the content wrapper. */
  bodyClassName?: string;
  /** Heading level of the title. 3 on a page that groups its panels under section heads of its own. */
  level?: 2 | 3;
}

/** The basic surface of every page: a titled card inside the page grid. */
export function Panel({ title, description, tag, info, actions, span = 12, flush = false, className, bodyClassName, level = 2, children, ...rest }: PanelProps) {
  const caption = description ?? tag;
  const Heading = level === 3 ? "h3" : "h2";
  return (
    // Checky knows every panel as a box by its title (lib/checkyBoxes.ts). A page can name one with data-checky-target.
    <Card
      data-checky-box=""
      data-checky-title={typeof title === "string" ? title : undefined}
      className={cn("col-span-12 min-w-0 gap-0 py-0", SPAN[span], className)}
      {...rest}
    >
      <header className="flex flex-wrap items-start gap-x-4 gap-y-2 px-5 pt-4 pb-3">
        <div className="flex min-w-48 flex-1 flex-col gap-0.5">
          <div className="flex items-center gap-1">
            <Heading className={cardTitle}>{title}</Heading>
            {info ? <InfoTip label={typeof title === "string" ? `About ${title}` : undefined}>{info}</InfoTip> : null}
          </div>
          {caption ? <div className={cn("truncate", cardCaption)}>{caption}</div> : null}
        </div>
        {actions ? <div className="flex max-w-full min-w-0 flex-wrap items-center gap-2 sm:shrink-0">{actions}</div> : null}
      </header>
      <div className={cn(flush ? "min-w-0" : "flex min-w-0 flex-col gap-3 px-5 pb-5", bodyClassName)}>{children}</div>
    </Card>
  );
}
