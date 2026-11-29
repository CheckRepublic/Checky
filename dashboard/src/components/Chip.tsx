import type { ComponentProps, ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

/**
 * Who wrote something (det: measured, llm: Checky from a model, dm: Checky's verdict from the decision model),
 * how it went (success, warning, danger) or a plain label (neutral).
 * "core" and "out" are the older names of success and danger.
 */
export type ChipTone = "neutral" | "det" | "llm" | "dm" | "success" | "warning" | "danger" | "info" | "bonus" | "core" | "out";

const VARIANT = {
  neutral: "neutral",
  det: "det",
  llm: "llm",
  dm: "dm",
  success: "success",
  warning: "warning",
  danger: "danger",
  info: "info",
  bonus: "bonus",
  core: "success",
  out: "danger",
} as const satisfies Record<ChipTone, ComponentProps<typeof Badge>["variant"]>;

interface ChipProps extends Omit<ComponentProps<"span">, "children"> {
  tone?: ChipTone;
  /** Mono type, for ids such as a thinker name or a note kind. */
  mono?: boolean;
  children: ReactNode;
}

/**
 * Small label. Always a bare span with its text as direct content: the replaced-row test in
 * scripts/test-ask.mjs matches `<span ...>replaced`. The tone "dm" is drawn dashed: it marks a decision model.
 */
export function Chip({ tone = "neutral", mono = false, className, children, ...rest }: ChipProps) {
  return (
    <Badge variant={VARIANT[tone]} className={cn("max-w-full align-middle", mono && "font-mono text-[11.5px]", className)} {...rest}>
      {children}
    </Badge>
  );
}
