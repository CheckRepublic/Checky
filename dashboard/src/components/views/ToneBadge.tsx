import type { ComponentProps, ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

export type BadgeTone = "red" | "warn" | "green" | "muted";

const TEXT: Record<BadgeTone, string> = {
  red: "text-destructive",
  warn: "text-warning",
  green: "text-success",
  muted: "text-muted-foreground",
};

/**
 * What Checky reads from the urgency (lib/checkyNotice.ts, docs/adr/0302). A yellow badge is not alarming
 * enough to walk to. A caller that knows the meaning ("worse") passes its own data-checky-tone.
 */
const CHECKY_TONE: Record<BadgeTone, string | undefined> = { red: "alert", warn: undefined, green: "better", muted: "same" };

interface ToneBadgeProps extends Omit<ComponentProps<"span">, "children"> {
  /** How urgent the thing is. This scale is separate from the colours that say who wrote a note. */
  tone: BadgeTone;
  children: ReactNode;
}

/** A count or a short word on the urgency scale, drawn as coloured text after a dot. */
export function ToneBadge({ tone, className, children, ...rest }: ToneBadgeProps) {
  return (
    <Badge
      variant="ghost"
      data-checky-tone={CHECKY_TONE[tone]}
      className={cn("h-auto gap-1.5 px-0 align-middle text-[13px] font-medium tabular-nums hover:bg-transparent", TEXT[tone], className)}
      {...rest}
    >
      <span className="size-1.5 shrink-0 rounded-full bg-current" aria-hidden="true" />
      {children}
    </Badge>
  );
}
