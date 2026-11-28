"use client";

import { Handle, Position, ReactFlowProvider, type Edge, type EdgeProps, type EdgeTypes, type Node, type NodeProps, type NodeTypes } from "@xyflow/react";
import { useContext, useMemo, useState } from "react";

import { MarkerPrefix, markerId } from "@/components/flow/FlowEdge";
import { FlowFrame } from "@/components/flow/FlowFrame";
import { EdgeSwatch, LegendItem, LegendRow } from "@/components/flow/Legend";
import { EDGE_STROKE, FADED, NODE_BASE, NODE_SELECTED, type EdgeTone } from "@/components/flow/marks";
import { ThinkerChip } from "@/components/ThinkerChip";
import { formatInt } from "@/lib/format";
import { THINKER_TYPE_LABEL } from "@/lib/levels";
import { SOURCE_WIDTH, dotKey, layoutPipeline, pipelineEdges, sourceId, type DotStatus, type Placed, type ThinkerState } from "@/lib/pipeline";
import type { PipelineSource } from "@/lib/types";
import { cn } from "@/lib/utils";

/** How a dot is drawn. A status that is not listed is drawn grey, with its name as the tooltip. */
const DOT: Record<string, string> = {
  done: "bg-success",
  partial: "bg-warning-strong",
  failed: "bg-destructive",
  waits: "border border-warning-strong bg-transparent",
  never: "bg-border-strong",
  running: "bg-primary animate-pulse ring-2 ring-primary/30",
  pending: "border border-dashed border-muted-foreground bg-transparent",
};
const DOT_TEXT: Record<string, string> = {
  done: "done",
  partial: "partial: something is still missing",
  failed: "failed",
  waits: "waits: the last attempt was stopped, or an input is gone",
  never: "never ran",
  running: "running now",
  pending: "not yet in this round",
};

export function StatusDot({ status, title, className }: { status: DotStatus; title?: string; className?: string }) {
  return <i className={cn("inline-block size-2.5 shrink-0 rounded-[3px]", DOT[status] ?? "bg-faint", className)} title={title ?? DOT_TEXT[status] ?? status} />;
}

export const STATUS_LEGEND: readonly DotStatus[] = ["done", "running", "partial", "failed", "waits", "never"];
export const statusText = (status: DotStatus): string => DOT_TEXT[status] ?? status;

type ThinkerNodeData = {
  state: ThinkerState;
  /** Status per frame key from a round under way or a replay. It wins over the status of the export. */
  overlay: ReadonlyMap<string, DotStatus>;
  /** Share of the running thinker's own work that is done, 0 to 1. null: not running, or it does not say. */
  progress: number | null;
  running: boolean;
  selected: boolean;
  faded: boolean;
  /** The kinds of this thinker that the thinker in focus reads. */
  marked: ReadonlySet<string>;
  /** Name of the level of the thinker, for the tooltip. */
  levelName: string;
};
type ThinkerNode = Node<ThinkerNodeData, "thinker">;
type SourceNode = Node<{ name: string; faded: boolean }, "source">;
type LevelNode = Node<{ level: number; name: string }, "level">;
type PipeNode = ThinkerNode | SourceNode | LevelNode;
type PipeEdge = Edge<{ path: string; tone: EdgeTone; optional: boolean; faded: boolean; title: string }, "pipe">;

const HANDLE = "pointer-events-none size-px min-h-0 min-w-0 border-0 opacity-0";
const FRAME_TEXT: Record<string, string> = { repo: "repository", snapshot: "snapshot", pair: "step between two snapshots" };
const MAX_KINDS = 3;

function ThinkerCard({ data }: NodeProps<ThinkerNode>) {
  const { state, overlay } = data;
  const kinds = state.produces.length > MAX_KINDS + 1 ? state.produces.slice(0, MAX_KINDS) : state.produces;
  return (
    <div
      className={cn(
        NODE_BASE,
        "relative flex size-full min-w-0 flex-col gap-1.5 overflow-hidden px-2.5 py-2",
        "group-hover/node:border-primary group-focus-visible/node:border-primary group-focus-visible/node:ring-2 group-focus-visible/node:ring-ring/50",
        data.selected && NODE_SELECTED,
        data.running && "border-primary ring-2 ring-primary/40",
        data.faded && FADED,
      )}
    >
      <Handle type="target" position={Position.Left} isConnectable={false} className={HANDLE} />
      <ThinkerChip
        thinker={state.thinker.id}
        type={state.thinker.type}
        className="max-w-full self-start truncate"
        title={`${state.thinker.id}: a ${THINKER_TYPE_LABEL[state.thinker.type] ?? state.thinker.type} thinker of level E${state.thinker.level}${data.levelName ? ` (${data.levelName})` : ""}. It runs once per ${FRAME_TEXT[state.thinker.frame] ?? state.thinker.frame}. The colour of the name says who writes its notes: grey a rule, amber an LLM, dashed a decision model. Click the card to see its runs.`}
      />
      <span className="flex min-w-0 flex-wrap items-center gap-[3px]" title={`One square per ${FRAME_TEXT[state.thinker.frame] ?? state.thinker.frame} this thinker runs on. The colour is how its last attempt there ended.`}>
          {state.dots.map((dot) => {
            const status = overlay.get(dotKey(state.thinker.id, dot.frame)) ?? dot.status;
            return <StatusDot key={dot.frame} status={status} title={`${dot.frame === "repo" ? "The whole repository" : `${state.thinker.frame === "pair" ? "Step" : "Snapshot"} ${dot.label}`}: ${statusText(status)}.${dot.run?.started_at ? ` Last attempt ${dot.run.started_at.replace("T", " ").replace("Z", " UTC")}.` : ""}`} />;
          })}
          {state.light ? (
            <span className="ml-0.5 flex items-center gap-[3px] text-[10px] text-muted-foreground tabular-nums" title={`${state.light.frames} more snapshots or steps in between, analysed for metrics and drift only. The worst state among them: ${statusText(state.light.status)}.`}>
              <StatusDot status={state.light.status} className="size-1.5 rounded-full" />+{state.light.frames}
            </span>
          ) : null}
      </span>
      <ul className="m-0 flex list-none flex-col p-0 text-[11px] leading-[16px]">
        {kinds.map((item) => (
          <li
            key={item.kind}
            className={cn("flex min-w-0 items-baseline justify-between gap-2 text-muted-foreground", data.marked.has(item.kind) && "font-semibold text-primary")}
            title={`This thinker writes notes of the kind ${item.kind}. ${formatInt(item.notes)} of them are on the board now${data.marked.has(item.kind) ? ", and the thinker in focus reads them" : ""}.`}
          >
            <span className="truncate font-mono">{item.kind}</span>
            <span className="shrink-0 tabular-nums">{formatInt(item.notes)}</span>
          </li>
        ))}
        {kinds.length < state.produces.length ? <li className="text-faint">+{state.produces.length - kinds.length} more kinds</li> : null}
        {state.produces.length === 0 ? <li className="text-faint" title="This thinker writes no notes of its own. It links notes that exist.">writes relations only</li> : null}
      </ul>
      {data.running ? (
        <span className="absolute inset-x-0 bottom-0 h-1 bg-primary/15" title={data.progress === null ? "Running now. This thinker does not say how far it is." : `Running now: ${Math.round(data.progress * 100)}% of its own work is done.`}>
          <i className={cn("block h-full bg-primary transition-[width] duration-300", data.progress === null && "w-1/3 animate-pulse")} style={data.progress === null ? undefined : { width: `${Math.round(data.progress * 100)}%` }} />
        </span>
      ) : null}
      <Handle type="source" position={Position.Right} isConnectable={false} className={HANDLE} />
    </div>
  );
}

/** A first input: something outside the board that a thinker reads. Drawn dashed, it is no thinker. */
function SourceCard({ data }: NodeProps<SourceNode>) {
  return (
    <div
      className={cn("flex size-full items-center rounded-full border border-dashed border-border-strong bg-muted px-3.5 text-[12px] font-medium text-foreground transition-opacity", data.faded && FADED)}
      title={`${data.name}: a first input. It lies outside the board, and the thinkers it points at read it and write the first notes from it.`}
    >
      <span className="truncate">
        {data.name}
      </span>
      <Handle type="source" position={Position.Right} isConnectable={false} className={HANDLE} />
    </div>
  );
}

function LevelLabel({ data }: NodeProps<LevelNode>) {
  return (
    <div className="flex size-full items-end pb-2 text-[12px] font-semibold whitespace-nowrap text-muted-foreground">
      {data.level < 0 ? data.name : `E${data.level}${data.name ? ` ${data.name}` : ""}`}
    </div>
  );
}

function PipeEdgePath({ data }: EdgeProps<PipeEdge>) {
  const prefix = useContext(MarkerPrefix);
  if (!data) return null;
  return (
    <g className={cn("transition-opacity duration-150", data.faded && "opacity-10")}>
      <path
        d={data.path}
        className={cn("fill-none [stroke-linecap:round]", EDGE_STROKE[data.tone], data.optional && "[stroke-dasharray:4_4]")}
        style={{ strokeWidth: data.tone === "same" ? 1 : 1.75 }}
        markerEnd={`url(#${markerId(prefix, data.tone)})`}
      >
        <title>{data.title}</title>
      </path>
      {/* an edge of the thinker in focus is live: light dashes travel along it, from the writer to the reader */}
      {data.tone === "same" ? null : <path d={data.path} className="pipe-flow fill-none stroke-card [stroke-linecap:round]" style={{ strokeWidth: 1.75 }} aria-hidden="true" />}
    </g>
  );
}

const NODE_TYPES: NodeTypes = { thinker: ThinkerCard, source: SourceCard, level: LevelLabel };
const EDGE_TYPES: EdgeTypes = { pipe: PipeEdgePath };
const FIT = { padding: 0.04, maxZoom: 1.1 };
const NO_KINDS: ReadonlySet<string> = new Set();

/**
 * The line of an edge between two placed cards. Forward: from the right side to the left side of the next
 * column. Inside one column: out of the right side and back in on the right side, through the gutter.
 * Backward: from the left side to the right side of an earlier column.
 */
function edgePath(from: Placed, to: Placed): string {
  const fromY = from.y + from.height / 2;
  const toY = to.y + to.height / 2;
  if (Math.abs(from.x - to.x) < 1) {
    const x = from.x + from.width;
    const bulge = 26 + Math.min(22, Math.abs(toY - fromY) / 14);
    return `M${x},${fromY} C${x + bulge},${fromY} ${x + bulge},${toY} ${x + 3},${toY}`;
  }
  const forward = to.x > from.x;
  const startX = forward ? from.x + from.width : from.x;
  const endX = forward ? to.x - 3 : to.x + to.width + 3;
  const reach = Math.max(28, Math.abs(endX - startX) / 2) * (forward ? 1 : -1);
  return `M${startX},${fromY} C${startX + reach},${fromY} ${endX - reach},${toY} ${endX},${toY}`;
}

interface PipelineCanvasProps {
  states: readonly ThinkerState[];
  sources: readonly PipelineSource[];
  levels: readonly { level: number; name: string }[];
  overlay: ReadonlyMap<string, DotStatus>;
  /** The thinker that runs now, live or in a replay. It is in focus while nothing else is. */
  running: { thinker: string; progress: number | null } | null;
  selected: string | null;
  onSelect: (thinker: string | null) => void;
}

function Canvas({ states, sources, levels, overlay, running, selected, onSelect }: PipelineCanvasProps) {
  const [hovered, setHovered] = useState<string | null>(null);
  const thinkers = useMemo(() => states.map((state) => state.thinker), [states]);
  const layout = useMemo(() => layoutPipeline(thinkers, sources), [thinkers, sources]);
  const edgeList = useMemo(() => pipelineEdges(thinkers, sources), [thinkers, sources]);

  const focus = hovered ?? selected ?? running?.thinker ?? null;
  const near = useMemo(() => {
    if (!focus) return null;
    const ids = new Set([focus]);
    for (const edge of edgeList) {
      if (edge.from === focus) ids.add(edge.to);
      if (edge.to === focus) ids.add(edge.from);
    }
    return ids;
  }, [focus, edgeList]);
  // per writer: the kinds the thinker in focus reads from it
  const marked = useMemo(() => {
    const kinds = new Map<string, Set<string>>();
    for (const edge of edgeList) if (edge.to === focus) kinds.set(edge.from, new Set(edge.kinds));
    return kinds;
  }, [focus, edgeList]);

  const nodes = useMemo<PipeNode[]>(() => {
    const out: PipeNode[] = [];
    const place = (id: string) => layout.nodes.get(id);
    const names = new Map(levels.map((level) => [level.level, level.name]));
    if (sources.length > 0) out.push({ id: "level:inputs", type: "level", position: { x: 0, y: 0 }, width: SOURCE_WIDTH, height: 36, data: { level: -1, name: "First inputs" }, focusable: false, selectable: false, zIndex: 10 });
    for (const label of layout.labels) {
      out.push({ id: `level:${label.level}`, type: "level", position: { x: label.x, y: 0 }, width: label.width, height: 36, data: { level: label.level, name: names.get(label.level) ?? "" }, focusable: false, selectable: false, zIndex: 10 });
    }
    for (const source of sources) {
      const at = place(sourceId(source.name));
      if (at) out.push({ id: at.id, type: "source", position: { x: at.x, y: at.y }, width: at.width, height: at.height, data: { name: source.name, faded: near !== null && !near.has(at.id) }, focusable: false, zIndex: 10 });
    }
    for (const state of states) {
      const at = place(state.thinker.id);
      if (!at) continue;
      const isRunning = running?.thinker === state.thinker.id;
      out.push({
        id: at.id,
        type: "thinker",
        position: { x: at.x, y: at.y },
        width: at.width,
        height: at.height,
        className: "group/node cursor-pointer rounded-lg outline-none",
        ariaLabel: `${state.thinker.id}, ${state.thinker.type} thinker of level ${state.thinker.level}`,
        zIndex: 10,
        data: { state, overlay, progress: isRunning ? running.progress : null, running: isRunning, selected: selected === at.id, faded: near !== null && !near.has(at.id), marked: marked.get(at.id) ?? NO_KINDS, levelName: names.get(state.thinker.level) ?? "" },
      });
    }
    return out;
  }, [layout, states, sources, levels, overlay, running, selected, near, marked]);

  const edges = useMemo<PipeEdge[]>(() => {
    const out: PipeEdge[] = [];
    for (const edge of edgeList) {
      const from = layout.nodes.get(edge.from);
      const to = layout.nodes.get(edge.to);
      if (!from || !to) continue;
      const touches = focus !== null && (edge.from === focus || edge.to === focus);
      out.push({
        id: edge.id,
        type: "pipe",
        source: edge.from,
        target: edge.to,
        focusable: false,
        zIndex: touches ? 3 : 1,
        data: {
          path: edgePath(from, to),
          tone: touches ? "selected" : "same",
          optional: edge.optional,
          faded: focus !== null && !touches,
          title: edge.kinds.length > 0 ? `${edge.to} reads ${edge.kinds.join(", ")} from ${edge.from}${edge.optional ? " (optional)" : ""}` : `${edge.to} reads ${edge.from.replace("source:", "")}`,
        },
      });
    }
    return out;
  }, [edgeList, layout, focus]);

  const thinkerId = (node: PipeNode): string | null => (node.type === "thinker" ? node.id : null);
  return (
    <div className="flex flex-col gap-3">
      <div className="relative max-h-[82vh] min-h-[420px] w-full" style={{ aspectRatio: `${Math.round(layout.width + 60)} / ${Math.round(layout.height + 60)}` }}>
        <FlowFrame<PipeNode, PipeEdge>
          nodes={nodes}
          edges={edges}
          nodeTypes={NODE_TYPES}
          edgeTypes={EDGE_TYPES}
          label="Pipeline of the thinkers, from the first inputs on the left to the briefings on the right"
          nodeHint="Press Enter to see the runs of this thinker."
          edgeHint="An edge leads from the thinker that writes a kind to a thinker that reads it."
          fit={FIT}
          onNodeClick={(_event, node) => {
            const id = thinkerId(node);
            if (id) onSelect(selected === id ? null : id);
          }}
          onNodeMouseEnter={(_event, node) => setHovered(thinkerId(node))}
          onNodeMouseLeave={() => setHovered(null)}
          onNodeFocus={(id) => setHovered(id && layout.nodes.has(id) && !id.startsWith("source:") ? id : null)}
          onActivate={(kind, id) => {
            if (kind === "node" && !id.startsWith("source:") && !id.startsWith("level:")) onSelect(selected === id ? null : id);
          }}
          onPaneClick={() => onSelect(null)}
          onEscape={() => onSelect(null)}
        />
      </div>
      <LegendRow label="Legend of the pipeline">
        {STATUS_LEGEND.map((status) => (
          <LegendItem key={status} mark={<StatusDot status={status} />}>
            {status === "waits" ? "waits" : status === "never" ? "never ran" : status}
          </LegendItem>
        ))}
        <LegendItem mark={<EdgeSwatch tone="same" width={1} />}>writes for</LegendItem>
        <LegendItem mark={<EdgeSwatch tone="selected" />}>of the thinker under the pointer, selected or running</LegendItem>
        <li className="text-faint">One dot per snapshot or step. A dashed edge is an optional input.</li>
      </LegendRow>
    </div>
  );
}

/** The thinkers by level with the first inputs on the left, drawn from the catalogue of the export. */
export function PipelineCanvas(props: PipelineCanvasProps) {
  return (
    <ReactFlowProvider>
      <Canvas {...props} />
    </ReactFlowProvider>
  );
}
