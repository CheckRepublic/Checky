"use client";

import { ReactFlowProvider, useReactFlow, type EdgeTypes, type NodeTypes } from "@xyflow/react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import { DirectionMark, Magnitude, VerdictChip } from "@/components/DriftMarks";
import { spreadAnchors } from "@/components/flow/anchors";
import { FlowEdge, type FlowEdgeType } from "@/components/flow/FlowEdge";
import { FlowFrame } from "@/components/flow/FlowFrame";
import { elkOptions, layoutGraph, type LayoutResult } from "@/components/flow/layout";
import { EdgeSwatch, HaloSwatch, LegendDivider, LegendItem, LegendRow, NodeSwatch } from "@/components/flow/Legend";
import { NODE_ADDED, NODE_CYCLE_ADDED, NODE_CYCLE_REMOVED, NODE_REMOVED, NODE_SELECTED, edgeWidth, type EdgeTone } from "@/components/flow/marks";
import { CARD_WRAPPER, CARD_Z, CardNode, type CardNodeType } from "@/components/flow/nodes";
import { NoteLink } from "@/components/NoteLink";
import { segmentItemClass, segmentTrackClass } from "@/components/Segmented";
import { subTitle } from "@/components/type";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import type { DiffEdge, DiffGraphModel, DiffNode, EdgeStatus } from "@/lib/diffGraph";
import { cn } from "@/lib/utils";

interface Props {
  repo: string;
  model: DiffGraphModel;
  scopeParam?: string;
}

type Selection = { kind: "edge" | "node"; id: string } | null;

const STATUS_LABEL: Record<EdgeStatus, string> = { added: "new", removed: "removed", changed: "weight changed", retargeted: "other imports", same: "unchanged" };
const LIST_LIMIT = 40;

// Module scope, so React Flow sees the same objects on every render.
const NODE_TYPES: NodeTypes = { card: CardNode };
const EDGE_TYPES: EdgeTypes = { flow: FlowEdge };

const NODE_HEIGHT = 44;
const CHAR = 7.9;
const FIT = { padding: { top: 56, left: 28, right: 28, bottom: 60 }, maxZoom: 1.15 };

const LAYOUT = elkOptions({
  "elk.algorithm": "layered",
  "elk.direction": "RIGHT",
  "elk.randomSeed": 1,
  "elk.aspectRatio": 1.8,
  "elk.spacing.nodeNode": 22,
  // Edges are drawn as curves between the card sides, so ELK need not keep room for its own routes.
  "elk.spacing.edgeNode": 2,
  "elk.spacing.edgeEdge": 1,
  "elk.layered.spacing.edgeNodeBetweenLayers": 2,
  "elk.layered.spacing.edgeEdgeBetweenLayers": 1,
  "elk.spacing.componentComponent": 36,
  "elk.layered.spacing.nodeNodeBetweenLayers": 56,
  "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES",
  "elk.padding": "[top=16,left=16,bottom=16,right=16]",
});

/** Edge tone by status; removed edges are grey and dashed, unchanged ones the lightest line. */
const STATUS_TONE: Record<EdgeStatus, EdgeTone> = { same: "same", added: "added", removed: "removed", changed: "changed", retargeted: "retargeted" };

function edgeLabel(edge: DiffEdge): string | undefined {
  if (edge.status === "added") return `+${edge.after ?? ""}`;
  if (edge.status === "removed") return `-${edge.before ?? ""}`;
  if (edge.status === "changed") return `${edge.before ?? "?"} > ${edge.after ?? "?"}`;
  if (edge.status === "retargeted" && edge.imports) return `+${edge.imports.added} -${edge.imports.removed}`;
  return undefined;
}

function nodeSubtitle(node: DiffNode): string {
  const status = node.status === "added" ? "new module" : node.status === "removed" ? "removed module" : node.files !== null ? `${node.files.toLocaleString("en-US")} files` : "";
  const cycle = node.cycle === "added" ? "in a new cycle" : node.cycle === "removed" ? "left a cycle" : "";
  return [status, cycle].filter(Boolean).join(" · ");
}

/** Wide enough for the name and for the longest second line ("41 files · in a new cycle"). */
function nodeWidth(node: DiffNode): number {
  return Math.max(96, Math.ceil(node.id.length * CHAR + 32), Math.ceil(nodeSubtitle(node).length * 6 + 32));
}

function nodeTone(node: DiffNode): string {
  return cn(node.status === "added" && NODE_ADDED, node.status === "removed" && NODE_REMOVED, node.cycle === "added" && NODE_CYCLE_ADDED, node.cycle === "removed" && NODE_CYCLE_REMOVED);
}

/** Status of an edge as a line sample and a word, so long lists stay quiet. */
function StatusMark({ status, cycle = false }: { status: EdgeStatus; cycle?: boolean }) {
  return (
    <span className="inline-flex shrink-0 items-center gap-2 text-xs whitespace-nowrap text-muted-foreground">
      {cycle ? <span className="font-medium text-destructive">cycle</span> : null}
      <EdgeSwatch tone={STATUS_TONE[status]} />
      {STATUS_LABEL[status]}
    </span>
  );
}

const hint = "text-xs text-muted-foreground";
const facts = "flex flex-wrap items-center gap-x-3 gap-y-1";

function ItemDetail({ repo, model, id }: { repo: string; model: DiffGraphModel; id: string }) {
  const item = model.items[id];
  if (!item) {
    return (
      <li className="rounded-md bg-muted px-3 py-2.5">
        <NoteLink repo={repo} id={id} />
      </li>
    );
  }
  return (
    <li className="flex flex-col items-start gap-1.5 rounded-md bg-muted px-3 py-2.5">
      <NoteLink repo={repo} id={item.id} className="text-[13px] leading-snug font-medium">
        {item.title}
      </NoteLink>
      <span className={facts}>
        <DirectionMark direction={item.direction} />
        <Magnitude value={item.magnitude} />
      </span>
      {item.verdict ? (
        <span className={facts}>
          <NoteLink repo={repo} id={item.verdict.id} title="Open the verdict with its basis">
            <VerdictChip value={item.verdict.value} label={item.verdict.label} />
          </NoteLink>
          {item.verdict.againstDerivedAdr ? <span className={hint}>against a derived decision: a signal, not a violation</span> : null}
        </span>
      ) : (
        <span className={hint}>no verdict of the decision model</span>
      )}
      {item.changes.length > 0 ? (
        <span className={facts}>
          <span className={hint} title="Changes merged between the two snapshots in these modules">
            linked changes
          </span>
          {item.changes.map((change) => (
            <NoteLink key={change.id} repo={repo} id={change.id} className="font-mono text-xs" title={change.title}>
              {change.label}
            </NoteLink>
          ))}
        </span>
      ) : null}
      {item.code.length > 0 ? (
        <span className={facts}>
          <span className={hint}>code</span>
          {item.code.map((place) =>
            place.url ? (
              <a key={place.label} href={place.url} target="_blank" rel="noreferrer" className="font-mono text-xs">
                {place.label}
              </a>
            ) : (
              <span key={place.label} className="font-mono text-xs">
                {place.label}
              </span>
            ),
          )}
        </span>
      ) : null}
    </li>
  );
}

/** Draws the diff graph with React Flow and the ELK layered layout. The layout is fixed: nodes cannot be dragged. */
export function DiffGraphCanvas(props: Props) {
  return (
    <ReactFlowProvider>
      <DiffGraphFlow {...props} />
    </ReactFlowProvider>
  );
}

function DiffGraphFlow({ repo, model, scopeParam }: Props) {
  const flow = useReactFlow<CardNodeType, FlowEdgeType>();
  const [layout, setLayout] = useState<LayoutResult | null>(null);
  const [failed, setFailed] = useState(false);
  const [selection, setSelection] = useState<Selection>(null);
  const [hover, setHover] = useState<string | null>(null);
  const pathname = usePathname();
  const params = useSearchParams();
  const state = failed ? "failed" : layout ? "ready" : "loading";

  const widths = useMemo(() => new Map(model.nodes.map((node) => [node.id, nodeWidth(node)])), [model]);
  const changed = useMemo(
    () => model.edges.filter((edge) => edge.status !== "same").sort((a, b) => b.size - a.size || a.id.localeCompare(b.id)),
    [model],
  );

  useEffect(() => {
    if (model.nodes.length === 0) return;
    let cancelled = false;
    layoutGraph({
      boxes: model.nodes.map((node) => ({ id: node.id, width: widths.get(node.id) ?? 96, height: NODE_HEIGHT })),
      edges: model.edges.map((edge) => ({ id: edge.id, source: edge.source, target: edge.target })),
      options: LAYOUT,
    })
      .then((result) => {
        if (!cancelled) setLayout(result);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [model, widths]);

  // What stays at full strength: the module under the pointer (or the selected one) with its edges,
  // or the selected edge with its two modules.
  const focus = useMemo(() => {
    const keep = new Set<string>();
    const near = new Set<string>();
    const activeNode = hover ?? (selection?.kind === "node" ? selection.id : null);
    if (activeNode) {
      keep.add(activeNode);
      for (const edge of model.edges) {
        if (edge.source !== activeNode && edge.target !== activeNode) continue;
        near.add(edge.id);
        keep.add(edge.source);
        keep.add(edge.target);
      }
      return { dimming: true, keep, near };
    }
    const edge = selection?.kind === "edge" ? model.edges.find((entry) => entry.id === selection.id) : undefined;
    if (edge) {
      keep.add(edge.source);
      keep.add(edge.target);
      return { dimming: true, keep, near };
    }
    return { dimming: false, keep, near };
  }, [model, hover, selection]);

  const nodes = useMemo<CardNodeType[]>(() => {
    if (!layout) return [];
    return model.nodes.flatMap((node) => {
      const position = layout.positions.get(node.id);
      if (!position) return [];
      const subtitle = nodeSubtitle(node);
      return [
        {
          id: node.id,
          type: "card",
          position,
          width: widths.get(node.id),
          height: NODE_HEIGHT,
          className: CARD_WRAPPER,
          zIndex: CARD_Z,
          ariaLabel: [node.id, subtitle].filter(Boolean).join(", "),
          data: {
            title: node.id,
            subtitle: subtitle || undefined,
            tone: cn(nodeTone(node), selection?.kind === "node" && selection.id === node.id && NODE_SELECTED),
            faded: focus.dimming && !focus.keep.has(node.id),
          },
        },
      ];
    });
  }, [model, layout, focus, selection, widths]);

  const maxWeight = useMemo(() => Math.max(2, ...model.edges.map((edge) => edge.after ?? edge.before ?? 1)), [model]);
  const anchors = useMemo(() => {
    if (!layout) return new Map<string, { source: number; target: number }>();
    const boxes = new Map(model.nodes.map((node) => [node.id, { y: layout.positions.get(node.id)?.y ?? 0, height: NODE_HEIGHT }]));
    return spreadAnchors(model.edges, boxes);
  }, [model, layout]);

  const edges = useMemo<FlowEdgeType[]>(() => {
    if (!layout) return [];
    return model.edges.map((edge) => {
      const isSelected = selection?.kind === "edge" && selection.id === edge.id;
      const isNear = focus.near.has(edge.id);
      const weight = edge.after ?? edge.before ?? 1;
      const title = `${edge.source} uses ${edge.target}: ${STATUS_LABEL[edge.status]}, ${edge.before ?? 0} references at ${model.pair.fromLabel}, ${edge.after ?? 0} at ${model.pair.toLabel}`;
      return {
        id: edge.id,
        type: "flow",
        source: edge.source,
        target: edge.target,
        className: "cursor-pointer",
        ariaLabel: title,
        // Changes above unchanged context, the selection above everything.
        zIndex: isSelected ? 3 : edge.status === "same" ? 1 : 2,
        data: {
          tone: isSelected ? "selected" : STATUS_TONE[edge.status],
          width: edgeWidth(weight, maxWeight) + (isSelected ? 0.5 : 0),
          faded: focus.dimming && !isSelected && !isNear,
          label: edgeLabel(edge),
          title,
          halo: edge.inNewCycle,
          sourceOffset: anchors.get(edge.id)?.source,
          targetOffset: anchors.get(edge.id)?.target,
        },
      };
    });
  }, [model, layout, focus, selection, maxWeight, anchors]);

  // A row of the side list brings its edge into the middle of the canvas, at a readable zoom.
  const reveal = useCallback(
    (id: string) => {
      setSelection({ kind: "edge", id });
      const edge = model.edges.find((entry) => entry.id === id);
      const a = edge ? layout?.positions.get(edge.source) : undefined;
      const b = edge ? layout?.positions.get(edge.target) : undefined;
      if (!edge || !a || !b) return;
      const x = (a.x + (widths.get(edge.source) ?? 0) / 2 + b.x + (widths.get(edge.target) ?? 0) / 2) / 2;
      const y = (a.y + b.y + NODE_HEIGHT) / 2;
      void flow.setCenter(x, y, { zoom: Math.max(flow.getZoom(), 0.9), duration: 400 });
    },
    [flow, layout, model, widths],
  );

  const scopeHref = (scope: "all" | "changes") => {
    const next = new URLSearchParams(params.toString());
    if (scopeParam) next.set(scopeParam, scope);
    return `${pathname}?${next.toString()}`;
  };

  const edge: DiffEdge | undefined = selection?.kind === "edge" ? model.edges.find((entry) => entry.id === selection.id) : undefined;
  const node: DiffNode | undefined = selection?.kind === "node" ? model.nodes.find((entry) => entry.id === selection.id) : undefined;
  const { totals, hidden, drawn } = model;
  const empty = model.nodes.length === 0;
  const showAll = scopeParam && model.canShowAll && (hidden.modules > 0 || hidden.edges > 0) ? (
    <Link href={scopeHref("all")} scroll={false}>
      Show all {totals.modules} modules
    </Link>
  ) : null;

  const pick = "flex w-full items-center justify-between gap-3 rounded-md px-2 py-1.5 text-left text-[13px] text-foreground transition-colors hover:bg-row-hover";
  const picked = "bg-accent hover:bg-accent";
  const back = (
    <Button type="button" variant="ghost" size="xs" className="text-primary" onClick={() => setSelection(null)}>
      All changed edges
    </Button>
  );
  const scopeSwitch =
    scopeParam && model.canShowAll && !empty && (model.scope === "all" || hidden.modules > 0 || hidden.edges > 0) ? (
      <nav className={cn(segmentTrackClass, "shadow-card")} aria-label="Modules in the picture">
        <Link href={scopeHref("changes")} scroll={false} className={segmentItemClass} aria-current={model.scope === "changes" ? "true" : undefined}>
          Changed part
        </Link>
        <Link href={scopeHref("all")} scroll={false} className={segmentItemClass} aria-current={model.scope === "all" ? "true" : undefined}>
          All {totals.modules} modules
        </Link>
      </nav>
    ) : null;
  const scopeNote =
    drawn.changed < drawn.changedTotal
      ? `The ${drawn.changed} largest of ${drawn.changedTotal} changed edges are drawn, with their ${model.nodes.length} modules.`
      : !empty && (hidden.modules > 0 || hidden.edges > 0)
        ? `${hidden.modules} modules and ${hidden.edges} edges without a change are not drawn.`
        : null;
  const cycles = { added: model.nodes.some((entry) => entry.cycle === "added"), removed: model.nodes.some((entry) => entry.cycle === "removed") };

  return (
    <div className="grid min-w-0 grid-cols-1 overflow-hidden rounded-lg bg-card shadow-card xl:grid-cols-[minmax(0,1fr)_320px]">
      <div
        className={cn("relative w-full min-w-0 overflow-hidden", layout ? "max-h-[560px] min-h-[300px]" : model.nodes.length <= 8 ? "h-[300px]" : "h-[480px]")}
        // The canvas takes the shape of the graph, with room above for the scope switch and below for the zoom buttons.
        // w-full matters: with an auto width, min-height would widen the box through the aspect ratio.
        style={layout ? { aspectRatio: `${Math.round(layout.width + 56)} / ${Math.round(layout.height + 116)}` } : undefined}
      >
        {state === "ready" ? (
          <FlowFrame<CardNodeType, FlowEdgeType>
            nodes={nodes}
            edges={edges}
            nodeTypes={NODE_TYPES}
            edgeTypes={EDGE_TYPES}
            label={`Module graph of ${model.pair.toLabel} with the changes since ${model.pair.fromLabel}`}
            nodeHint="Press Enter to show what changed around this module."
            edgeHint="Press Enter to show the drift items of this edge."
            fit={FIT}
            minimap={model.nodes.length > 40}
            onNodeClick={(_, item) => setSelection({ kind: "node", id: item.id })}
            onEdgeClick={(_, item) => setSelection({ kind: "edge", id: item.id })}
            onPaneClick={() => setSelection(null)}
            onNodeMouseEnter={(_, item) => setHover(item.id)}
            onNodeMouseLeave={() => setHover(null)}
            onActivate={(kind, id) => setSelection({ kind, id })}
            onEscape={() => setSelection(null)}
          />
        ) : !empty ? (
          <Skeleton className="absolute inset-4 rounded-lg" />
        ) : null}
        {empty ? (
          <p className="absolute inset-0 flex flex-wrap content-center justify-center gap-x-2.5 gap-y-1 p-6 text-center text-[13px] text-muted-foreground">
            No module edge differs between {model.pair.fromLabel} and {model.pair.toLabel}: {totals.modules} modules and {totals.same} module edges are the same at both snapshots.{" "}
            {showAll}
          </p>
        ) : state === "loading" ? (
          <p className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full bg-card px-3 py-1.5 text-[13px] text-muted-foreground shadow-card">
            Laying out {model.nodes.length} modules
          </p>
        ) : null}
        {state === "failed" ? <p className="absolute inset-x-4 bottom-3 text-xs text-faint">The graph could not be drawn in this browser. The change tables hold the same changes.</p> : null}
        {scopeSwitch ? <div className="absolute top-3 left-3 z-10 flex flex-wrap items-center gap-2">{scopeSwitch}</div> : null}
      </div>

      {/* Beside the canvas the list scrolls inside the canvas height instead of stretching the row. */}
      <div className="relative min-w-0 border-t border-border xl:border-t-0 xl:border-l">
        <aside className="flex max-h-[560px] min-w-0 flex-col gap-3 overflow-y-auto px-4 py-4 xl:absolute xl:inset-0 xl:max-h-none" aria-live="polite">
          {edge ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="inline-flex flex-wrap items-center gap-1.5 font-mono text-[13px] font-semibold">
                  {edge.source}
                  <span className="font-sans font-normal text-faint" aria-label="to">
                    →
                  </span>
                  {edge.target}
                </h3>
                {back}
              </div>
              <div className={facts}>
                <StatusMark status={edge.status} cycle={edge.inNewCycle} />
                <span className="font-mono text-xs text-muted-foreground tabular-nums">
                  {edge.before ?? 0} references at {model.pair.fromLabel}, {edge.after ?? 0} at {model.pair.toLabel}
                </span>
              </div>
              {edge.items.length > 0 ? (
                <ul className="m-0 flex list-none flex-col gap-2 p-0">
                  {edge.items.map((id) => (
                    <ItemDetail key={id} repo={repo} model={model} id={id} />
                  ))}
                </ul>
              ) : (
                <p className={hint}>{edge.status === "same" ? "This edge did not change, so no drift item is about it." : "The export holds no drift item for this edge."}</p>
              )}
            </>
          ) : node ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-mono text-[13px] font-semibold">{node.id}</h3>
                {back}
              </div>
              <div className={cn(facts, "text-xs text-muted-foreground")}>
                <span className="inline-flex items-center gap-2">
                  {node.status === "added" ? <NodeSwatch tone={NODE_ADDED} /> : node.status === "removed" ? <NodeSwatch tone={NODE_REMOVED} /> : null}
                  {node.status === "added" ? "new module" : node.status === "removed" ? "removed module" : "module in both snapshots"}
                </span>
                {node.cycle === "added" ? (
                  <span className="inline-flex items-center gap-2 text-destructive">
                    <NodeSwatch tone={NODE_CYCLE_ADDED} />
                    in a new cycle
                  </span>
                ) : node.cycle === "removed" ? (
                  <span className="inline-flex items-center gap-2 text-success">
                    <NodeSwatch tone={NODE_CYCLE_REMOVED} />
                    left a cycle
                  </span>
                ) : null}
                {node.files !== null ? <span className="font-mono tabular-nums">{node.files.toLocaleString("en-US")} files</span> : null}
              </div>
              {node.items.length > 0 ? (
                <ul className="m-0 flex list-none flex-col gap-2 p-0">
                  {node.items.map((id) => (
                    <ItemDetail key={id} repo={repo} model={model} id={id} />
                  ))}
                </ul>
              ) : null}
              <ul className="-mx-2 m-0 flex list-none flex-col p-0">
                {model.edges
                  .filter((entry) => entry.source === node.id || entry.target === node.id)
                  .filter((entry) => entry.status !== "same")
                  .map((entry) => (
                    <li key={entry.id}>
                      <button type="button" className={pick} data-edge={entry.id} onClick={() => reveal(entry.id)}>
                        <span className="min-w-0 font-mono text-xs [overflow-wrap:anywhere]">{entry.id.replace("->", " → ")}</span>
                        <StatusMark status={entry.status} />
                      </button>
                    </li>
                  ))}
              </ul>
            </>
          ) : (
            <>
              <div className="flex items-baseline justify-between gap-2">
                <h3 className={subTitle}>Changed edges</h3>
                <span className="font-mono text-xs text-faint tabular-nums">{drawn.changedTotal}</span>
              </div>
              {changed.length === 0 ? (
                <p className={hint}>No module edge changed between {model.pair.fromLabel} and {model.pair.toLabel}.</p>
              ) : (
                <>
                  <p className={hint}>Largest first. Select one to find it in the graph and see its drift item.</p>
                  <ul className="-mx-2 m-0 flex list-none flex-col p-0">
                    {changed.slice(0, LIST_LIMIT).map((entry) => (
                      <li key={entry.id}>
                        <button
                          type="button"
                          className={cn(pick, hover && (entry.source === hover || entry.target === hover) && picked)}
                          data-edge={entry.id}
                          onClick={() => reveal(entry.id)}
                        >
                          <span className="min-w-0 font-mono text-xs [overflow-wrap:anywhere]">{entry.id.replace("->", " → ")}</span>
                          <StatusMark status={entry.status} cycle={entry.inNewCycle} />
                        </button>
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {drawn.changedTotal > Math.min(changed.length, LIST_LIMIT) ? (
                <p className={hint}>{drawn.changedTotal - Math.min(changed.length, LIST_LIMIT)} more are in the change tables.</p>
              ) : null}
            </>
          )}
        </aside>
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-border px-4 py-2.5 xl:col-span-2">
        <LegendRow>
          <LegendItem mark={<EdgeSwatch tone="added" />}>
            new <span className="tabular-nums">{totals.added}</span>
          </LegendItem>
          <LegendItem mark={<EdgeSwatch tone="removed" />}>
            removed <span className="tabular-nums">{totals.removed}</span>
          </LegendItem>
          <LegendItem mark={<EdgeSwatch tone="changed" />}>
            weight changed <span className="tabular-nums">{totals.changed}</span>
          </LegendItem>
          {totals.retargeted > 0 ? (
            <LegendItem mark={<EdgeSwatch tone="retargeted" />}>
              other imports <span className="tabular-nums">{totals.retargeted}</span>
            </LegendItem>
          ) : null}
          <LegendItem mark={<EdgeSwatch tone="same" />}>
            unchanged <span className="tabular-nums">{totals.same}</span>
          </LegendItem>
          {model.edges.some((entry) => entry.inNewCycle) ? (
            <LegendItem mark={<HaloSwatch />}>in a new cycle</LegendItem>
          ) : null}
          <LegendDivider />
          <LegendItem mark={<NodeSwatch tone={NODE_ADDED} />}>new module</LegendItem>
          <LegendItem mark={<NodeSwatch tone={NODE_REMOVED} />}>removed module</LegendItem>
          {cycles.added ? <LegendItem mark={<NodeSwatch tone={NODE_CYCLE_ADDED} />}>in a new cycle</LegendItem> : null}
          {cycles.removed ? <LegendItem mark={<NodeSwatch tone={NODE_CYCLE_REMOVED} />}>left a cycle</LegendItem> : null}
        </LegendRow>
        {scopeNote || !model.canShowAll || model.truncated ? (
          <span className="ml-auto text-xs text-faint">
            {scopeNote}
            {!model.canShowAll || model.truncated ? `${scopeNote ? " " : ""}The whole graph is too large to draw.` : null}
          </span>
        ) : null}
      </div>
    </div>
  );
}
