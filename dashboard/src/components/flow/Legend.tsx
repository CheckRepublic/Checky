import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

import { ARROW_FILL, COUNTER, COUNTER_TONE, EDGE_HALO, EDGE_STROKE, NODE_BASE, type EdgeTone } from "./marks";

// Legend swatches use the classes of the marks on the canvas (marks.ts), so legend and canvas
// cannot disagree. Plain server-safe markup: usable from client and server components.

export function LegendRow({ children, className, label = "Legend" }: { children: ReactNode; className?: string; label?: string }) {
  return (
    <ul className={cn("m-0 flex list-none flex-wrap items-center gap-x-4 gap-y-1.5 p-0 text-xs text-muted-foreground", className)} aria-label={label}>
      {children}
    </ul>
  );
}

export function LegendItem({ mark, children }: { mark: ReactNode; children: ReactNode }) {
  return (
    <li className="inline-flex items-center gap-1.5 whitespace-nowrap">
      {mark}
      {children}
    </li>
  );
}

/** A short edge with its arrowhead. */
export function EdgeSwatch({ tone, width = 1.75, dashed = false }: { tone: EdgeTone; width?: number; dashed?: boolean }) {
  return (
    <svg width="26" height="10" viewBox="0 0 26 10" className="shrink-0 overflow-visible" aria-hidden="true">
      <path d="M1,5 L19,5" className={cn("fill-none [stroke-linecap:round]", EDGE_STROKE[tone], dashed && "[stroke-dasharray:4_3]")} style={{ strokeWidth: width }} />
      <path d="M17,1.4 L25,5 L17,8.6 z" className={ARROW_FILL[tone]} />
    </svg>
  );
}

/** The red band under an edge that closed a new cycle. */
export function HaloSwatch() {
  return (
    <svg width="26" height="10" viewBox="0 0 26 10" className="shrink-0" aria-hidden="true">
      <path d="M3,5 L23,5" className={cn("fill-none [stroke-linecap:round]", EDGE_HALO)} style={{ strokeWidth: 7 }} />
    </svg>
  );
}

/** A tiny module card in the given state. */
export function NodeSwatch({ tone }: { tone?: string }) {
  return <i className={cn(NODE_BASE, "block h-3 w-[18px] shrink-0 rounded-[4px] shadow-none", tone)} aria-hidden="true" />;
}

export function CounterSwatch({ tone, children = 3 }: { tone: keyof typeof COUNTER_TONE; children?: ReactNode }) {
  return (
    <i className={cn(COUNTER, COUNTER_TONE[tone], "h-4 min-w-4 text-[10px] not-italic")} aria-hidden="true">
      {children}
    </i>
  );
}

export function LegendDivider() {
  return <li className="h-3 w-px bg-border" aria-hidden="true" />;
}
