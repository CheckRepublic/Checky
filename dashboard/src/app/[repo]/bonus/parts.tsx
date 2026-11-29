import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/*
  The page's type and spacing in one place, so every panel reads alike (docs/adr/0328): 12px for footnotes
  and captions, 13px for labels and secondary text, 14px for body text, 16px for panel titles, 18px for
  section heads and the sentence that leads a panel, 28px for a figure. 11px is left to chart axes.
*/

/** A caveat a claim depends on: small, but always visible, in the style of the verdict ledger's footnote. */
export const FOOTNOTE = "border-t border-dashed border-border pt-2.5 text-xs text-faint";

/** The last row of a flush panel: its folds and links, at the same inset as the content. */
export const PANEL_FOOT = "flex min-w-0 flex-wrap items-baseline gap-x-6 gap-y-2 border-t px-5 py-3 text-[13px]";

/** The small label over a block inside a panel: "Which way the measures went". */
export const BLOCK_LABEL = "text-[13px] font-semibold text-foreground";

/** Fold content that reaches the panel edges, for a table inside a PANEL_FOOT row. */
export const FOLD_TABLE = "-mx-5 mt-3 -mb-3 border-t";

/** A Lead at the top of a flush panel, ruled off from the content under it. */
export const LEAD_BLOCK = "border-b px-5 pb-4";

/**
 * The head of one of the page's topics, in the order of the challenge's questions. A grid child of its own,
 * with more space above than below, so the topics read as groups of panels and not as one long column.
 */
export function SectionHead({ title, className }: { title: string; className?: string }) {
  return (
    <header className={cn("col-span-12 mt-3 border-b border-border pb-2 lg:mt-5", className)}>
      <h2 className="text-lg leading-snug font-semibold text-foreground">{title}</h2>
    </header>
  );
}

/** The sentence that leads a panel, with one quieter line under it. */
export function Lead({ sentence, detail, className }: { sentence: ReactNode; detail?: ReactNode; className?: string }) {
  return (
    <div className={cn("flex flex-col gap-1", className)}>
      {sentence ? <p className="max-w-5xl text-lg leading-snug font-semibold text-pretty text-foreground">{sentence}</p> : null}
      {detail ? <div className="max-w-5xl text-[13px] text-pretty text-muted-foreground">{detail}</div> : null}
    </div>
  );
}
