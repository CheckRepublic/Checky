import type { ThinkerType } from "@/lib/types";
import { cn } from "@/lib/utils";

interface ShareBarProps {
  /** From 0 to 1. */
  share: number;
  /** A decision model gets a lighter fill: its cost is real but it is not an LLM call. */
  type?: ThinkerType;
  className?: string;
  /** Classes of the fill, for example a wider minimum so a share of one percent stays visible. */
  fillClassName?: string;
}

/** The bar of the Runs page: a muted track with a chart-1 fill. */
export function ShareBar({ share, type, className, fillClassName }: ShareBarProps) {
  const percent = Math.min(100, Math.max(0, share * 100));
  return (
    <span aria-hidden="true" className={cn("block h-1.5 min-w-14 flex-1 overflow-hidden rounded-full bg-muted", className)}>
      <i className={cn("block h-full min-w-0.5 rounded-full bg-chart-1", type === "decision_model" && "bg-chart-1/40", fillClassName)} style={{ width: `${percent.toFixed(2)}%` }} />
    </span>
  );
}
