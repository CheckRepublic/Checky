import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { InfoTip } from "@/components/InfoTip";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

// Pieces of a Check24-style result card, shared by the findings list and the fix-first cards of the briefing.

interface LabelChipProps {
  /** "brand" for what the briefing names, "neutral" for a plain fact such as "new since t0". */
  tone?: "brand" | "neutral";
  /** Text of the info tip. Without it the chip has no icon. */
  tip?: ReactNode;
  title?: string;
  children: ReactNode;
}

/** The label at the top of a result card. Only for facts the data states, never for a marketing claim. */
export function LabelChip({ tone = "brand", tip, title, children }: LabelChipProps) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex h-[25px] max-w-full items-center gap-0.5 rounded-2xl px-2 text-base leading-none font-semibold whitespace-nowrap",
        tone === "brand" ? "bg-chart-1/15 text-chart-1" : "bg-border text-foreground",
      )}
    >
      {children}
      {tip ? (
        <InfoTip label={`About "${typeof children === "string" ? children : "this label"}"`} className="-mr-1 text-current hover:text-current">
          {tip}
        </InfoTip>
      ) : null}
    </span>
  );
}

/** The one primary action of a result card: a 40px pill, full width on a phone. */
export function ResultAction({ href, children, className }: { href: string; children: ReactNode; className?: string }) {
  return (
    <Button asChild size="lg" className={cn("w-full text-lg font-normal md:w-auto md:min-w-[200px]", className)}>
      <AppLink href={href}>{children}</AppLink>
    </Button>
  );
}

/** The secondary action at the bottom left of a result card, a plain text link. */
export const RESULT_LINK = "text-sm font-normal text-primary no-underline hover:underline underline-offset-2";
