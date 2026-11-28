"use client";

import {
  Background,
  BackgroundVariant,
  MiniMap,
  Panel,
  ReactFlow,
  useReactFlow,
  type Edge,
  type EdgeMouseHandler,
  type EdgeTypes,
  type FitViewOptions,
  type Node,
  type NodeMouseHandler,
  type NodeTypes,
} from "@xyflow/react";
import { Maximize, Minus, Plus } from "lucide-react";
import { useEffect, useId, useRef, type FocusEvent, type KeyboardEvent, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

import { FlowMarkers, MarkerPrefix } from "./FlowEdge";

/*
  React Flow reads its colours from --xy-* variables. They are set to the app's tokens here, so the
  canvas follows the light/dark class on <html> like every other element, without reading computed
  styles in JavaScript.
*/
const THEME = cn(
  "[--xy-background-color:transparent]",
  "[--xy-background-pattern-color:color-mix(in_oklab,var(--border-strong)_45%,transparent)]",
  "[--xy-minimap-background-color:var(--card)]",
  "[--xy-minimap-mask-background-color:color-mix(in_oklab,var(--surface-muted)_70%,transparent)]",
  "[--xy-minimap-mask-stroke-color:var(--border)]",
  "[--xy-minimap-node-background-color:var(--border)]",
  "[--xy-edge-stroke:var(--border-strong)]",
  "[--xy-handle-background-color:transparent]",
  "[--xy-attribution-background-color:transparent]",
  "font-sans text-foreground",
);

/**
 * The zoom buttons are drawn here instead of with the Controls of React Flow: its buttons can only be
 * styled through descendant selectors on library class names, while this is the app's own button.
 */
function ZoomButton({ label, onClick, children }: { label: string; onClick: () => void; children: ReactNode }) {
  return (
    <Button type="button" variant="secondary" size="icon-sm" className="border-border text-muted-foreground shadow-card hover:border-primary hover:text-primary" aria-label={label} title={label} onClick={onClick}>
      {children}
    </Button>
  );
}

export const MIN_ZOOM = 0.1;
export const MAX_ZOOM = 2.5;

interface FlowFrameProps<N extends Node, E extends Edge> {
  nodes: N[];
  edges: E[];
  nodeTypes: NodeTypes;
  edgeTypes: EdgeTypes;
  /** Accessible name of the canvas. */
  label: string;
  /** Read by screen readers when a node gets focus. */
  nodeHint: string;
  edgeHint: string;
  /** Used for the first fit, for the fit button and when the container changes size. */
  fit: FitViewOptions<N>;
  minimap?: boolean;
  onNodeClick?: NodeMouseHandler<N>;
  onEdgeClick?: EdgeMouseHandler<E>;
  onPaneClick?: () => void;
  onNodeMouseEnter?: NodeMouseHandler<N>;
  onNodeMouseLeave?: NodeMouseHandler<N>;
  /** Enter on a focused node or edge. */
  onActivate?: (kind: "node" | "edge", id: string) => void;
  /** A node got or lost keyboard focus, so focus can show the same neighbourhood as hovering. */
  onNodeFocus?: (id: string | null) => void;
  /** Escape inside the canvas. */
  onEscape?: () => void;
  /** Space activates a focused node or edge as Enter does, for a canvas where activating selects. */
  spaceActivates?: boolean;
  /**
   * Tab visits every node before the first edge. React Flow draws the edges before the nodes in the
   * document, so the plain tab order would start on the edges.
   */
  nodesFirst?: boolean;
  children?: ReactNode;
  className?: string;
}

/**
 * React Flow set up as a read-only diagram: nodes are fixed by the layout, nothing can be
 * connected or deleted, the page keeps scrolling when the pointer is over the canvas
 * (zoom is on pinch or ctrl/cmd + wheel), and focusable nodes and edges activate on Enter.
 */
export function FlowFrame<N extends Node, E extends Edge>({
  nodes,
  edges,
  nodeTypes,
  edgeTypes,
  label,
  nodeHint,
  edgeHint,
  fit,
  minimap = false,
  onNodeClick,
  onEdgeClick,
  onPaneClick,
  onNodeMouseEnter,
  onNodeMouseLeave,
  onActivate,
  onNodeFocus,
  onEscape,
  spaceActivates = false,
  nodesFirst = false,
  children,
  className,
}: FlowFrameProps<N, E>) {
  const prefix = `flow${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  const flow = useReactFlow<N, E>();
  const wrapper = useRef<HTMLDivElement>(null);
  const fitRef = useRef(fit);
  useEffect(() => {
    fitRef.current = fit;
  }, [fit]);

  // A canvas that mounts in a tab, or a window that changes size, would otherwise keep a viewport
  // fitted to the old size. The first observation is skipped: the fitView prop covers the first paint.
  useEffect(() => {
    const element = wrapper.current;
    if (!element) return;
    let last: { width: number; height: number } | null = null;
    let frame = 0;
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      const { width, height } = entry.contentRect;
      const changed = last !== null && (Math.abs(width - last.width) > 1 || Math.abs(height - last.height) > 1);
      last = { width, height };
      if (!changed || width === 0 || height === 0) return;
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => void flow.fitView(fitRef.current));
    });
    observer.observe(element);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [flow]);

  const idOf = (target: EventTarget | null, kind: "node" | "edge"): string | null => {
    if (!(target instanceof Element)) return null;
    const element = target.closest<HTMLElement | SVGElement>(`.react-flow__${kind}`);
    return element?.dataset.id ?? null;
  };

  /** The focusable nodes, then the focusable edges, each in document order. */
  const stops = (): (HTMLElement | SVGElement)[] => {
    const element = wrapper.current;
    if (!element) return [];
    return [
      ...element.querySelectorAll<HTMLElement>(".react-flow__node[tabindex='0']"),
      ...element.querySelectorAll<SVGElement>(".react-flow__edge[tabindex='0']"),
    ];
  };

  // Moves Tab through stops() instead of the document order. Leaving the canvas is left to the browser,
  // with every stop taken out of the order for that one key press, so focus lands where it would have.
  const tabInOrder = (event: KeyboardEvent<HTMLDivElement>): boolean => {
    const list = stops();
    const index = list.indexOf(event.target as HTMLElement | SVGElement);
    if (index < 0) return false;
    const next = index + (event.shiftKey ? -1 : 1);
    if (next >= 0 && next < list.length) {
      event.preventDefault();
      list[next]?.focus();
      return true;
    }
    for (const stop of list) stop.setAttribute("tabindex", "-1");
    window.setTimeout(() => {
      for (const stop of list) stop.setAttribute("tabindex", "0");
    }, 0);
    return true;
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      onEscape?.();
      return;
    }
    if (event.key === "Tab" && nodesFirst && tabInOrder(event)) return;
    if (!(event.key === "Enter" || (spaceActivates && event.key === " ")) || !onActivate) return;
    // Only the focused element itself: Enter on a button inside a panel keeps its own meaning.
    const node = event.target instanceof HTMLElement && event.target.classList.contains("react-flow__node") ? idOf(event.target, "node") : null;
    const edge = event.target instanceof SVGElement && event.target.classList.contains("react-flow__edge") ? idOf(event.target, "edge") : null;
    if (node) onActivate("node", node);
    else if (edge) onActivate("edge", edge);
    else return;
    event.preventDefault();
  };

  const onFocus = (event: FocusEvent<HTMLDivElement>) => {
    // Tabbing into the canvas lands on the first edge (forwards) or the last node (backwards) of the
    // document. It goes to the first node or the last edge instead. Only for keyboard focus: a click on
    // an edge must keep its focus.
    if (nodesFirst && event.target instanceof Element && event.target.matches(":focus-visible")) {
      const list = stops();
      const from = event.relatedTarget;
      if (list.includes(event.target as HTMLElement | SVGElement) && !(from instanceof Element && list.includes(from as HTMLElement | SVGElement))) {
        const forwards = !(from instanceof Node) || Boolean(from.compareDocumentPosition(event.target) & Node.DOCUMENT_POSITION_FOLLOWING);
        const wanted = forwards ? list[0] : list.at(-1);
        if (wanted && wanted !== event.target) {
          wanted.focus();
          return;
        }
      }
    }
    if (onNodeFocus && event.target instanceof HTMLElement && event.target.classList.contains("react-flow__node")) onNodeFocus(idOf(event.target, "node"));
  };
  const onBlur = (event: FocusEvent<HTMLDivElement>) => {
    if (onNodeFocus && event.target instanceof HTMLElement && event.target.classList.contains("react-flow__node")) onNodeFocus(null);
  };

  return (
    <MarkerPrefix value={prefix}>
      <div ref={wrapper} className={cn("relative size-full", className)} onKeyDown={onKeyDown} onFocus={onFocus} onBlur={onBlur}>
        <FlowMarkers prefix={prefix} />
        <ReactFlow<N, E>
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          aria-label={label}
          className={THEME}
          fitView
          fitViewOptions={fit}
          minZoom={MIN_ZOOM}
          maxZoom={MAX_ZOOM}
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable={false}
          nodesFocusable
          edgesFocusable
          deleteKeyCode={null}
          selectionKeyCode={null}
          multiSelectionKeyCode={null}
          panOnDrag
          zoomOnScroll={false}
          panOnScroll={false}
          preventScrolling={false}
          zoomOnPinch
          zoomOnDoubleClick
          // Stacking is set by hand: group boxes at 0, edges at 1 to 3, cards at 10. The automatic modes
          // lift an edge between two grouped cards to the level of the cards, so it would cross their text.
          zIndexMode="manual"
          ariaLabelConfig={{
            "node.a11yDescription.default": nodeHint,
            "node.a11yDescription.keyboardDisabled": nodeHint,
            "edge.a11yDescription.default": edgeHint,
            "minimap.ariaLabel": "Overview of the whole graph",
          }}
          onNodeClick={onNodeClick}
          onEdgeClick={onEdgeClick}
          onPaneClick={onPaneClick}
          onNodeMouseEnter={onNodeMouseEnter}
          onNodeMouseLeave={onNodeMouseLeave}
        >
          <Background variant={BackgroundVariant.Dots} gap={22} size={1.2} />
          <Panel position="bottom-left" className="m-3 flex gap-1" aria-label="Zoom">
            <ZoomButton label="Zoom in" onClick={() => void flow.zoomIn({ duration: 200 })}>
              <Plus />
            </ZoomButton>
            <ZoomButton label="Zoom out" onClick={() => void flow.zoomOut({ duration: 200 })}>
              <Minus />
            </ZoomButton>
            <ZoomButton label="Fit to view" onClick={() => void flow.fitView({ ...fit, duration: 300 })}>
              <Maximize />
            </ZoomButton>
          </Panel>
          {minimap ? (
            <MiniMap
              position="top-right"
              pannable
              zoomable
              nodeBorderRadius={6}
              nodeColor={(node) => (node.type === "box" ? "transparent" : "var(--border-strong)")}
              nodeStrokeColor={(node) => (node.type === "box" ? "var(--border)" : "transparent")}
              nodeStrokeWidth={4}
              className="overflow-hidden rounded-lg border border-border shadow-card max-md:hidden"
              style={{ width: 160, height: 104 }}
            />
          ) : null}
          {children}
        </ReactFlow>
      </div>
    </MarkerPrefix>
  );
}
