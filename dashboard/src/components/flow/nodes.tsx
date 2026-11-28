"use client";

import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";

import { cn } from "@/lib/utils";

import { COUNTER, COUNTER_TONE, FADED, GROUP_BOX, GROUP_CHIP, NODE_BASE } from "./marks";

export type CardNodeData = {
  title: string;
  subtitle?: string;
  /** Classes for the state of the card (cycle, marked, selected, added ...), from marks.ts. */
  tone?: string;
  faded?: boolean;
  /** Small counter at the upper right, for example the number of findings. */
  count?: number;
  countTone?: keyof typeof COUNTER_TONE;
  countLabel?: string;
};

export type CardNodeType = Node<CardNodeData, "card">;
export type BoxNodeType = Node<{ label: string }, "box">;

// Edges always run from the right side of a card to the left side of the next, matching the
// left-to-right layout. The handles only anchor the edges; nothing can be connected by hand.
const HANDLE = "pointer-events-none size-px min-h-0 min-w-0 border-0 opacity-0";

/** A module as a compact card. The wrapper of React Flow carries focus; the card reacts to it through group/node. */
export function CardNode({ data }: NodeProps<CardNodeType>) {
  return (
    <div
      className={cn(
        NODE_BASE,
        "relative flex size-full min-w-0 flex-col justify-center gap-0.5 px-3",
        "group-hover/node:border-primary group-focus-visible/node:border-primary group-focus-visible/node:ring-2 group-focus-visible/node:ring-ring/50",
        data.tone,
        data.faded && FADED,
      )}
    >
      <Handle type="target" position={Position.Left} isConnectable={false} className={HANDLE} />
      <span className="truncate font-mono text-[13px] leading-tight font-semibold" title={data.title}>
        {data.title}
      </span>
      {data.subtitle ? <span className="truncate text-[11px] leading-tight text-muted-foreground tabular-nums">{data.subtitle}</span> : null}
      {data.count ? (
        <span className={cn(COUNTER, COUNTER_TONE[data.countTone ?? "red"], "absolute -top-2 -right-2 ring-2 ring-card")} title={data.countLabel}>
          {data.count}
        </span>
      ) : null}
      <Handle type="source" position={Position.Right} isConnectable={false} className={HANDLE} />
    </div>
  );
}

/** A group of modules: a lightly tinted container with its name as a chip at the top left. */
export function BoxNode({ data }: NodeProps<BoxNodeType>) {
  return (
    <div className={cn(GROUP_BOX, "relative size-full")}>
      <span className={cn(GROUP_CHIP, "absolute top-2.5 left-3")}>{data.label}</span>
    </div>
  );
}

/** Cards lie above every edge (see zIndexMode in FlowFrame). */
export const CARD_Z = 10;

/** Class for the wrapper of a card node: the focus ring is drawn by the card, not by the browser outline. */
export const CARD_WRAPPER = "group/node rounded-lg outline-none";
