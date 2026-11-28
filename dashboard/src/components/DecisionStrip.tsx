"use client";

import { useState } from "react";

import { DOT_RADIUS, type StripLane, type StripLayout } from "@/lib/decisionStrip";
import { cn } from "@/lib/utils";

export interface StripDecision {
  id: string;
  adrId: string;
  title: string;
  date: string;
  origin: "documented" | "derived" | "confirmed";
}

export interface StripLink {
  from: string;
  to: string;
  type: "supersedes" | "patches";
}

interface DecisionStripProps {
  layout: StripLayout;
  decisions: readonly StripDecision[];
  /** Relations that change a decision. They are drawn for the decision the reader points at. */
  links: readonly StripLink[];
}

const LANE_LABEL: Record<StripLane, string> = { reviewed: "Reviewed", reasoned: "Reason stated", guess: "Guesses" };

// A documented or confirmed decision is a solid navy mark. A draft is hollow, dashed and amber: a model wrote it.
const MARKER: Record<StripDecision["origin"], string> = {
  documented: "fill-chart-1 stroke-muted",
  confirmed: "fill-chart-1 stroke-muted",
  derived: "fill-llm-bg stroke-llm-strong [stroke-dasharray:3_2.5]",
};
const ARC: Record<StripLink["type"], string> = { supersedes: "stroke-[2]", patches: "[stroke-dasharray:6_4]" };
const LABEL_CHARS = 46;

/**
 * The decisions on a true time axis, in three lanes by how far each can be trusted. Decisions close in
 * time stack upwards. The strip is quiet until the reader points at a decision: then its title and the
 * relations that change it appear. A click goes to the decision below.
 */
export function DecisionStrip({ layout, decisions, links }: DecisionStripProps) {
  const [active, setActive] = useState<string | null>(null);
  const info = new Map(decisions.map((decision) => [decision.id, decision]));
  const at = new Map(layout.dots.map((dot) => [dot.id, dot]));
  const shown = active ? links.filter((link) => (link.from === active || link.to === active) && at.has(link.from) && at.has(link.to)) : [];
  const lit = new Set(shown.flatMap((link) => [link.from, link.to]));
  const dot = active ? at.get(active) : undefined;
  const decision = active ? info.get(active) : undefined;

  let label = null;
  if (dot && decision) {
    const title = decision.title.length > LABEL_CHARS ? `${decision.title.slice(0, LABEL_CHARS - 1)}…` : decision.title;
    const sub = `${decision.date} · ${decision.adrId}`;
    const width = Math.max(title.length * 6.1, sub.length * 5.6) + 18;
    const height = 34;
    // The label must not hide what it explains: the first place beside, above or below the mark that
    // lies inside the strip and covers none of the decisions the arcs lead to.
    const beside = Math.max(2, Math.min(dot.y - height / 2, layout.axisY - height - 2));
    const centred = Math.max(layout.left, Math.min(dot.x - width / 2, layout.width - width - 4));
    const places = [
      { x: dot.x + 14, y: beside },
      { x: dot.x - 14 - width, y: beside },
      { x: centred, y: dot.y - 14 - height },
      { x: centred, y: dot.y + 14 },
    ];
    const others = [...lit].filter((id) => id !== active).map((id) => at.get(id)).filter((entry) => entry !== undefined);
    const inside = (place: { x: number; y: number }) => place.x >= 2 && place.x + width <= layout.width - 2 && place.y >= 2 && place.y + height <= layout.axisY;
    const covers = (place: { x: number; y: number }) =>
      others.some((entry) => entry.x > place.x - 8 && entry.x < place.x + width + 8 && entry.y > place.y - 8 && entry.y < place.y + height + 8);
    const { x, y } = places.find((place) => inside(place) && !covers(place)) ?? places.find(inside) ?? { x: dot.x + 14, y: beside };
    label = (
      <g pointerEvents="none">
        <rect className="fill-popover stroke-border" x={x} y={y} width={width} height={height} rx={5} />
        <text className="fill-foreground text-[11px] font-medium" x={x + 9} y={y + 14}>
          {title}
        </text>
        <text className="fill-muted-foreground font-mono text-[10px] tabular-nums" x={x + 9} y={y + 27}>
          {sub}
        </text>
      </g>
    );
  }

  return (
    <div className="flex flex-col gap-1.5 rounded-lg bg-muted px-3 pt-2 pb-3">
      <div className="overflow-x-auto">
        <svg
          className="block w-full min-w-[640px]"
          viewBox={`0 0 ${layout.width} ${layout.height}`}
          role="group"
          aria-label="Decisions on a time axis, in lanes by how far each can be trusted"
        >
          <defs>
            <marker id="strip-arrow" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto">
              <path d="M1,1.5 L9,5 L1,8.5" className="fill-none stroke-muted-foreground stroke-[1.6]" />
            </marker>
          </defs>
          {layout.bands.map((band) => (
            <rect key={band.x} className="fill-foreground/[0.07]" x={band.x} y={layout.top} width={Math.max(band.width, 2)} height={layout.axisY - layout.top} />
          ))}
          {layout.lanes.map((lane, index) => (
            <g key={lane.lane}>
              {index > 0 ? <line className="stroke-border" x1={layout.left - 4} x2={layout.right} y1={lane.top} y2={lane.top} /> : null}
              <text className="fill-muted-foreground text-[11px]" x={4} y={lane.baseline + 4}>
                {LANE_LABEL[lane.lane]}
              </text>
              {lane.count === 0 ? (
                <text className="fill-faint text-[11px]" x={layout.left + 6} y={lane.baseline + 4}>
                  none yet
                </text>
              ) : null}
            </g>
          ))}
          <line className="stroke-border-strong stroke-[1.5]" x1={layout.left - 4} x2={layout.right} y1={layout.axisY} y2={layout.axisY} />
          {layout.ticks.map((tick) => (
            <g key={tick.label}>
              <line className="stroke-border-strong" x1={tick.x} x2={tick.x} y1={layout.axisY} y2={layout.axisY + 5} />
              <text className="fill-faint font-mono text-[10.5px] tabular-nums" x={tick.x} y={layout.axisY + 19} textAnchor="middle">
                {tick.label}
              </text>
            </g>
          ))}
          {shown.map((link) => {
            const from = at.get(link.from);
            const to = at.get(link.to);
            if (!from || !to) return null;
            // an arc over the dots between two columns, a bulge to the left inside one column
            const apart = Math.abs(from.x - to.x);
            const lift = Math.min(Math.min(from.y, to.y) - layout.top - 4, 22 + apart * 0.1);
            const control = apart < 24 ? `${Math.min(from.x, to.x) - 34},${(from.y + to.y) / 2}` : `${(from.x + to.x) / 2},${Math.min(from.y, to.y) - lift}`;
            return (
              <path
                key={`${link.from}|${link.to}|${link.type}`}
                className={cn("fill-none stroke-muted-foreground stroke-[1.5]", ARC[link.type])}
                d={`M${from.x},${from.y} Q${control} ${to.x},${to.y}`}
                markerEnd="url(#strip-arrow)"
                pointerEvents="none"
              />
            );
          })}
          {layout.dots.map((entry) => {
            const one = info.get(entry.id);
            if (!one) return null;
            const dimmed = active !== null && entry.id !== active && !lit.has(entry.id);
            return (
              <a
                key={entry.id}
                href={`#adr-${entry.id}`}
                aria-label={`${one.date}: ${one.title}`}
                className="outline-none"
                onMouseEnter={() => setActive(entry.id)}
                onMouseLeave={() => setActive((current) => (current === entry.id ? null : current))}
                onFocus={() => setActive(entry.id)}
                onBlur={() => setActive((current) => (current === entry.id ? null : current))}
              >
                {/* a larger target than the mark, so a dense column is still easy to point at */}
                <circle className="fill-transparent" cx={entry.x} cy={entry.y} r={DOT_RADIUS + 1.5} />
                {entry.id === active ? <circle className="fill-none stroke-ring stroke-2" cx={entry.x} cy={entry.y} r={DOT_RADIUS + 3.5} /> : null}
                <circle className={cn("stroke-[1.5] transition-opacity", MARKER[one.origin], dimmed && "opacity-35")} cx={entry.x} cy={entry.y} r={DOT_RADIUS} />
              </a>
            );
          })}
          {label}
        </svg>
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
          <i className="size-2.5 rounded-full bg-chart-1" />
          documented or confirmed
        </span>
        <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
          <i className="size-2.5 rounded-full border-[1.5px] border-dashed border-llm-strong bg-llm-bg" />
          draft written by a model
        </span>
        {layout.bands.length > 0 ? (
          <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
            <i className="h-3 w-3.5 bg-foreground/[0.12]" />
            the module structure changed most
          </span>
        ) : null}
        {links.length > 0 ? (
          <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
            <i className="h-0 w-6 border-t-[1.5px] border-dashed border-muted-foreground" />
            point at a decision to see what it changes
          </span>
        ) : null}
      </div>
    </div>
  );
}
