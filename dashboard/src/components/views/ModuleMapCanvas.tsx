"use client";

import { ReactFlowProvider, useReactFlow, type EdgeTypes, type NodeTypes } from "@xyflow/react";
import { Search } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { spreadAnchors } from "@/components/flow/anchors";
import { FlowEdge, type FlowEdgeType } from "@/components/flow/FlowEdge";
import { FlowFrame } from "@/components/flow/FlowFrame";
import { elkOptions, layoutGraph, type LayoutResult } from "@/components/flow/layout";
import { CounterSwatch, EdgeSwatch, LegendDivider, LegendItem, LegendRow, NodeSwatch } from "@/components/flow/Legend";
import { NODE_CYCLE, NODE_MARKED, NODE_SELECTED, edgeWidth, type EdgeTone } from "@/components/flow/marks";
import { BoxNode, CARD_WRAPPER, CARD_Z, CardNode, type BoxNodeType, type CardNodeType } from "@/components/flow/nodes";
import { NoteLink } from "@/components/NoteLink";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Slider } from "@/components/ui/slider";
import { mapHref, moduleHref } from "@/lib/links";
import { PERSONA_PARAM, parsePersona, withPersona } from "@/lib/persona";
import { cn } from "@/lib/utils";

import type { EdgeDetail, MapData, MapInitial, MapNode } from "./mapTypes";

interface ModuleMapCanvasProps {
  data: MapData;
  /** Modules to mark, for example the modules of a finding. */
  highlight: string[];
  initial?: MapInitial;
  /** Writes the state of the controls into the address, so the picture can be linked. */
  syncUrl?: boolean;
}

type EdgeRef = { src: string; dst: string };
type Status = "loading" | "ready" | "failed";
type MapFlowNode = CardNodeType | BoxNodeType;

const INT = new Intl.NumberFormat("en-US");
const COMPACT = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });

// Module scope, so React Flow sees the same objects on every render and does not remount the nodes.
const NODE_TYPES: NodeTypes = { card: CardNode, box: BoxNode };
const EDGE_TYPES: EdgeTypes = { flow: FlowEdge };

// The layout is fixed: the same graph gives the same picture in every run and at every window size.
const LAYOUT = {
  "elk.algorithm": "layered",
  "elk.aspectRatio": 1.6,
  "elk.direction": "RIGHT",
  "elk.randomSeed": 1,
  "elk.hierarchyHandling": "INCLUDE_CHILDREN",
  "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES",
  "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
  "elk.layered.layering.strategy": "COFFMAN_GRAHAM",
  "elk.layered.thoroughness": 12,
  "elk.layered.spacing.nodeNodeBetweenLayers": 56,
  "elk.spacing.nodeNode": 22,
  "elk.spacing.componentComponent": 40,
  // Edges are drawn as curves between the sides of the cards, not along ELK's routes. Room that ELK
  // would reserve for its own edge channels only pushes the layers apart, so it is kept minimal.
  "elk.spacing.edgeNode": 2,
  "elk.spacing.edgeEdge": 1,
  "elk.layered.spacing.edgeNodeBetweenLayers": 2,
  "elk.layered.spacing.edgeEdgeBetweenLayers": 1,
  "elk.padding": "[top=16,left=16,bottom=16,right=16]",
};

/** Card sizes in three modest steps by lines of code (or files), so size hints at weight. */
const STEP_WIDTH = [120, 136, 152] as const;
const STEP_HEIGHT = [44, 50, 56] as const;
/** IBM Plex Mono at 13px is about 7.9px per character; a long name widens its card up to a limit and then truncates. */
const CHAR = 7.9;
const MAX_WIDTH = 260;
const GROUP_LABEL = 44;
const MAX_FIT_ZOOM = 1.2;
/** In screen pixels; more at the bottom, where the zoom buttons sit. */
const FIT_PADDING = { top: 28, left: 28, right: 28, bottom: 60 };

function parseEdge(value: string | undefined): EdgeRef | null {
  if (!value) return null;
  const at = value.indexOf("->");
  if (at <= 0 || at + 2 >= value.length) return null;
  return { src: value.slice(0, at), dst: value.slice(at + 2) };
}

const edgeIdOf = (src: string, dst: string) => `e:${src}->${dst}`;
const groupIdOf = (name: string) => `g:${name}`;

const SIDE_TITLE = "text-sm font-semibold text-foreground";
const DIM_TEXT = "text-[13px] text-muted-foreground";
const SIDE_LINK = "text-[13px] text-primary hover:underline";
const MEMBER_LINK = "font-mono text-xs text-foreground hover:text-primary hover:underline";

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-border py-1.5 text-[13px] last:border-b-0">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="m-0 text-right font-mono tabular-nums">{children}</dd>
    </div>
  );
}

function Facts({ node }: { node: MapNode }) {
  return (
    <dl className="m-0 flex flex-col">
      <Fact label="Group">{node.group || "none"}</Fact>
      <Fact label="Files">{INT.format(node.files)}</Fact>
      <Fact label="Lines of code">{INT.format(node.loc)}</Fact>
      <Fact label="Used by">{node.fanIn} modules</Fact>
      <Fact label="Uses">{node.fanOut} modules</Fact>
      <Fact label="Cycle">{node.cycle === -1 ? "no" : "yes"}</Fact>
      <Fact label="Findings">{node.findings}</Fact>
    </dl>
  );
}

function SideBlock({ title, count, action, children }: { title: ReactNode; count?: number; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="flex min-w-0 flex-col gap-2 border-b border-border p-4 last:border-b-0">
      <div className="flex items-center justify-between gap-2">
        <h3 className={SIDE_TITLE}>
          {title}
          {count !== undefined ? <span className="ml-1.5 font-mono font-normal text-muted-foreground tabular-nums">{count}</span> : null}
        </h3>
        {action}
      </div>
      {children}
    </section>
  );
}

function CloseButton({ onClick }: { onClick: () => void }) {
  return (
    <Button type="button" variant="ghost" size="xs" onClick={onClick}>
      Close
    </Button>
  );
}

const ALL_GROUPS = "__all__";
/*
  The canvas takes the shape of the graph (aspect-ratio from the layout), between a floor that leaves
  room for the controls and a ceiling of about one screen. A wide, flat graph then gets a flat canvas
  instead of a tall one that is mostly empty.
*/
const CANVAS_SIZE = "min-h-[280px] max-h-[440px] md:min-h-[360px] md:max-h-[max(520px,calc(100vh-15rem))]";
const CANVAS_LOADING = "h-[420px] md:h-[max(520px,calc(100vh-15rem))]";
const STATE = "absolute top-1/2 left-1/2 z-10 -translate-x-1/2 -translate-y-1/2 rounded-full bg-card px-3 py-1.5 text-center shadow-card";

/** The interactive part of the module map: React Flow canvas, controls and the panel next to it. */
export function ModuleMapCanvas(props: ModuleMapCanvasProps) {
  return (
    <ReactFlowProvider>
      <ModuleMapFlow {...props} />
    </ReactFlowProvider>
  );
}

function ModuleMapFlow({ data, highlight, initial, syncUrl = false }: ModuleMapCanvasProps) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const persona = parsePersona(searchParams.get(PERSONA_PARAM));
  const flow = useReactFlow<MapFlowNode, FlowEdgeType>();
  const minLabel = useId();

  const byId = useMemo(() => new Map(data.nodes.map((node) => [node.id, node])), [data]);
  const indexFor = useCallback(
    (wanted: number) => {
      const index = data.weights.findIndex((weight) => weight >= wanted);
      return index === -1 ? Math.max(0, data.weights.length - 1) : index;
    },
    [data],
  );
  const startIndex = useMemo(() => indexFor(initial?.min ?? data.startWeight), [indexFor, initial?.min, data.startWeight]);
  // The weight the map shows without a `min` param. The address names `min` only when it differs,
  // so a map that was never touched keeps a clean address even when its lightest edge weighs more than 1.
  const defaultWeight = data.weights[indexFor(data.startWeight)] ?? 1;

  const [layout, setLayout] = useState<LayoutResult | null>(null);
  const [failed, setFailed] = useState(false);
  const [query, setQuery] = useState(initial?.q ?? "");
  const [group, setGroup] = useState(initial?.group && data.groups.includes(initial.group) ? initial.group : "");
  const [minIndex, setMinIndex] = useState(startIndex);
  // The address follows the slider when it is let go (or a key sets it), not on every step of a drag.
  const [committedIndex, setCommittedIndex] = useState(startIndex);
  const [cyclesOnly, setCyclesOnly] = useState(initial?.cycles === true && data.cycles.length > 0);
  const [selected, setSelected] = useState<string | null>(initial?.select && byId.has(initial.select) ? initial.select : null);
  const [edge, setEdge] = useState<EdgeRef | null>(parseEdge(initial?.edge));
  const [hover, setHover] = useState<string | null>(null);
  const [focused, setFocused] = useState<string | null>(null);
  const [detail, setDetail] = useState<{ key: string; value: EdgeDetail | null; stale?: boolean } | null>(null);
  const status: Status = failed ? "failed" : layout ? "ready" : "loading";

  const minWeight = data.weights[minIndex] ?? 1;
  const committedWeight = data.weights[committedIndex] ?? 1;
  const needle = query.trim().toLowerCase();
  const matches = useMemo(() => (needle ? data.nodes.filter((node) => node.id.toLowerCase().includes(needle)).map((node) => node.id) : []), [data, needle]);
  // One hit of the search counts as a selection.
  const pinned = selected ?? (matches.length === 1 ? (matches[0] ?? null) : null);

  const visibility = useMemo(() => {
    // What the filters alone let through. Every edge but the selected one is judged against this set.
    const inFilter = data.nodes.map((node) => (group === "" || node.group === group) && (!cyclesOnly || node.cycle !== -1));
    const passes = ([src, dst, weight]: MapData["edges"][number]): boolean => {
      const a = data.nodes[src];
      const b = data.nodes[dst];
      return Boolean(a && b && inFilter[src] && inFilter[dst] && weight >= minWeight && (!cyclesOnly || (a.cycle !== -1 && a.cycle === b.cycle)));
    };
    // The selected edge and its two modules stay in the picture, whatever the filters say.
    // Only that edge gets the exception: its modules bring no other hidden edge back.
    const selectedIndex = edge ? data.edges.findIndex(([src, dst]) => data.nodes[src]?.id === edge.src && data.nodes[dst]?.id === edge.dst) : -1;
    const selectedEdge = data.edges[selectedIndex];
    const kept = selectedEdge !== undefined && !passes(selectedEdge);
    const nodeShown = [...inFilter];
    if (selectedEdge) {
      nodeShown[selectedEdge[0]] = true;
      nodeShown[selectedEdge[1]] = true;
    }
    let edges = 0;
    const edgeShown = data.edges.map((item, index) => {
      const shown = index === selectedIndex || passes(item);
      if (shown) edges++;
      return shown;
    });
    return { nodeShown, edgeShown, nodes: nodeShown.filter(Boolean).length, edges, kept, selectedIndex };
  }, [data, group, cyclesOnly, minWeight, edge]);

  // Card sizes depend only on the data, so the layout runs once per data set. Filters only hide
  // elements afterwards; the positions never move.
  const sizes = useMemo(() => {
    const metric = (node: MapNode) => (data.nodes.some((other) => other.loc > 0) ? node.loc : node.files);
    const max = Math.max(1, ...data.nodes.map(metric));
    return new Map(
      data.nodes.map((node) => {
        const share = metric(node) / max;
        const step = share >= 0.45 ? 2 : share >= 0.12 ? 1 : 0;
        const width = Math.min(MAX_WIDTH, Math.max(STEP_WIDTH[step], Math.ceil(node.id.length * CHAR + 44)));
        return [node.id, { width, height: STEP_HEIGHT[step] }];
      }),
    );
  }, [data]);

  useEffect(() => {
    let cancelled = false;
    // Many modules use only one or two central modules. Without a bound they would all sit in one long layer.
    const groupSizes = new Map<string, number>();
    for (const node of data.nodes) {
      const key = data.boxed ? node.group : "";
      groupSizes.set(key, (groupSizes.get(key) ?? 0) + 1);
    }
    const layerBound = Math.max(5, Math.ceil(Math.sqrt(Math.max(...groupSizes.values())) * 1.3));
    const options = elkOptions({ ...LAYOUT, "elk.layered.layering.coffmanGraham.layerBound": layerBound });
    const grouped = (node: MapNode) => data.boxed && node.group !== "";
    layoutGraph({
      boxes: data.nodes.map((node) => ({ id: node.id, ...(sizes.get(node.id) ?? { width: STEP_WIDTH[0], height: STEP_HEIGHT[0] }), parent: grouped(node) ? groupIdOf(node.group) : undefined })),
      groups: data.boxed ? data.groups.map((name) => ({ id: groupIdOf(name), labelHeight: GROUP_LABEL })) : [],
      // Weak edges are left out of the layout of a large graph. They are drawn when the slider goes down.
      edges: data.edges.flatMap(([src, dst, weight]) => {
        const a = data.nodes[src];
        const b = data.nodes[dst];
        return a && b && weight >= data.startWeight ? [{ id: edgeIdOf(a.id, b.id), source: a.id, target: b.id }] : [];
      }),
      options,
      // ELK 0.10+ refuses a model order strategy on a nested graph laid out with its parent.
      groupOptions: Object.fromEntries(Object.entries(options).filter(([key]) => !key.includes("considerModelOrder"))),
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
  }, [data, sizes]);

  const active = hover ?? focused ?? pinned;

  // Who stays at full strength: the module in focus and its neighbours, or the two ends of the
  // selected edge, or the search hits. Everything else fades.
  const focus = useMemo(() => {
    const keep = new Set<string>();
    const near = new Set<number>();
    const activeIndex = active ? data.nodes.findIndex((node) => node.id === active) : -1;
    if (activeIndex !== -1 && visibility.nodeShown[activeIndex]) {
      keep.add(active as string);
      data.edges.forEach(([src, dst], index) => {
        if (!visibility.edgeShown[index] || (src !== activeIndex && dst !== activeIndex)) return;
        near.add(index);
        keep.add(data.nodes[src]?.id ?? "");
        keep.add(data.nodes[dst]?.id ?? "");
      });
      return { dimming: true, keep, near };
    }
    if (edge && visibility.selectedIndex !== -1) {
      keep.add(edge.src);
      keep.add(edge.dst);
      return { dimming: true, keep, near };
    }
    if (matches.length > 0) {
      for (const id of matches) keep.add(id);
      return { dimming: true, keep, near };
    }
    return { dimming: false, keep, near };
  }, [data, active, edge, matches, visibility]);

  const marked = useMemo(() => new Set(highlight), [highlight]);

  const nodes = useMemo<MapFlowNode[]>(() => {
    if (!layout) return [];
    const out: MapFlowNode[] = [];
    const groupShown = new Set(data.nodes.filter((_, index) => visibility.nodeShown[index]).map((node) => node.group));
    // A parent must come before its children in the list React Flow gets.
    for (const name of data.boxed ? data.groups : []) {
      const box = layout.groups.get(groupIdOf(name));
      if (!box) continue;
      out.push({
        id: groupIdOf(name),
        type: "box",
        position: { x: box.x, y: box.y },
        width: box.width,
        height: box.height,
        data: { label: name },
        hidden: !groupShown.has(name),
        selectable: false,
        focusable: false,
        // The group lies under its modules and must not catch the clicks that clear a selection.
        style: { pointerEvents: "none" },
        className: cn("transition-opacity duration-150", focus.dimming && "opacity-60"),
      });
    }
    data.nodes.forEach((node, index) => {
      const position = layout.positions.get(node.id);
      const size = sizes.get(node.id);
      if (!position || !size) return;
      const inGroup = data.boxed && node.group !== "" && layout.groups.has(groupIdOf(node.group));
      const files = `${INT.format(node.files)} ${node.files === 1 ? "file" : "files"}`;
      const findings = node.findings > 0 ? `, ${node.findings} ${node.findings === 1 ? "finding" : "findings"}` : "";
      out.push({
        id: node.id,
        type: "card",
        position,
        width: size.width,
        height: size.height,
        parentId: inGroup ? groupIdOf(node.group) : undefined,
        hidden: !visibility.nodeShown[index],
        className: CARD_WRAPPER,
        zIndex: CARD_Z,
        ariaLabel: `${node.id}: ${files}${findings}${node.cycle !== -1 ? ", part of a cycle" : ""}`,
        data: {
          title: node.id,
          // One quiet number keeps the cards narrow, so deep graphs still fit at a readable zoom; the side panel has the rest.
          subtitle: node.loc > 0 ? `${COMPACT.format(node.loc)} lines` : files,
          tone: cn(node.cycle !== -1 && NODE_CYCLE, marked.has(node.id) && NODE_MARKED, node.id === pinned && NODE_SELECTED),
          faded: focus.dimming && !focus.keep.has(node.id),
          count: node.findings,
          countTone: node.tone ?? "muted",
          countLabel: `${node.findings} ${node.findings === 1 ? "finding" : "findings"}`,
        },
      });
    });
    return out;
  }, [data, layout, sizes, visibility, focus, marked, pinned]);

  const maxWeight = useMemo(() => Math.max(2, ...data.edges.map((item) => item[2])), [data]);

  const anchors = useMemo(() => {
    if (!layout) return new Map<string, { source: number; target: number }>();
    const boxes = new Map(
      data.nodes.map((node) => {
        const group = data.boxed ? layout.groups.get(groupIdOf(node.group)) : undefined;
        return [node.id, { y: (layout.positions.get(node.id)?.y ?? 0) + (group?.y ?? 0), height: sizes.get(node.id)?.height ?? STEP_HEIGHT[0] }];
      }),
    );
    const shown = data.edges.flatMap(([src, dst], index) => {
      const a = data.nodes[src];
      const b = data.nodes[dst];
      return a && b && visibility.edgeShown[index] ? [{ id: edgeIdOf(a.id, b.id), source: a.id, target: b.id }] : [];
    });
    return spreadAnchors(shown, boxes);
  }, [data, layout, sizes, visibility]);

  const edges = useMemo<FlowEdgeType[]>(() => {
    if (!layout) return [];
    return data.edges.flatMap(([src, dst, weight], index) => {
      const a = data.nodes[src];
      const b = data.nodes[dst];
      if (!a || !b) return [];
      const isSelected = index === visibility.selectedIndex;
      const isNear = focus.near.has(index);
      const inCycle = a.cycle !== -1 && a.cycle === b.cycle;
      const tone: EdgeTone = isSelected ? "selected" : inCycle ? "cycle" : isNear ? "near" : "plain";
      const title = `${a.id} uses ${b.id}: ${INT.format(weight)} ${weight === 1 ? "reference" : "references"}`;
      return [
        {
          id: edgeIdOf(a.id, b.id),
          type: "flow",
          source: a.id,
          target: b.id,
          hidden: !visibility.edgeShown[index],
          className: "cursor-pointer",
          ariaLabel: title,
          zIndex: isSelected ? 3 : isNear ? 2 : 1,
          data: {
            tone,
            width: edgeWidth(weight, maxWeight) + (isSelected ? 0.5 : 0),
            faded: focus.dimming && !isNear && !isSelected,
            label: isSelected ? INT.format(weight) : undefined,
            title,
            sourceOffset: anchors.get(edgeIdOf(a.id, b.id))?.source,
            targetOffset: anchors.get(edgeIdOf(a.id, b.id))?.target,
          },
        },
      ];
    });
  }, [data, layout, visibility, focus, maxWeight, anchors]);

  // The view follows the filters that remove modules: fitted again with the positions kept.
  // Filters given by the address are part of the first fit, which the fitView prop does.
  const fitNodes = useMemo(() => {
    const shown = data.nodes.filter((_, index) => visibility.nodeShown[index]);
    const groups = data.boxed ? [...new Set(shown.map((node) => node.group).filter((name) => name !== ""))].map((name) => ({ id: groupIdOf(name) })) : [];
    return [...groups, ...shown.map((node) => ({ id: node.id }))];
  }, [data, visibility]);
  const fit = useMemo(() => ({ padding: FIT_PADDING, maxZoom: MAX_FIT_ZOOM, nodes: fitNodes }), [fitNodes]);
  const fittedFor = useRef(`${group}|${cyclesOnly}`);
  useEffect(() => {
    const key = `${group}|${cyclesOnly}`;
    if (status !== "ready" || fittedFor.current === key) return;
    fittedFor.current = key;
    void flow.fitView({ ...fit, duration: 300 });
  }, [flow, fit, group, cyclesOnly, status]);

  // The samples of an edge stay on the server until the edge is opened.
  const edgeKey = edge ? `${edge.src}->${edge.dst}` : null;
  useEffect(() => {
    if (!edge || !edgeKey) return;
    const abort = new AbortController();
    // The id of the graph note goes along: the answer must come from the graph this map was drawn from.
    const params = new URLSearchParams({ src: edge.src, dst: edge.dst, graph: data.graphNote });
    if (data.snapshot) params.set("snapshot", data.snapshot);
    fetch(`/api/${encodeURIComponent(data.repo)}/edge?${params.toString()}`, { signal: abort.signal })
      .then(async (response) => {
        // 409: a new export gave the snapshot another graph note after this page was loaded.
        if (response.status === 409) return { key: edgeKey, value: null, stale: true };
        return { key: edgeKey, value: response.ok ? ((await response.json()) as EdgeDetail) : null };
      })
      .then(setDetail)
      .catch(() => {
        if (!abort.signal.aborted) setDetail({ key: edgeKey, value: null });
      });
    return () => abort.abort();
  }, [data.repo, data.snapshot, data.graphNote, edge, edgeKey]);

  // Keep the state in the address without a round trip to the server.
  useEffect(() => {
    if (!syncUrl) return;
    const url = new URL(window.location.href);
    const set = (key: string, value: string | null) => {
      if (value === null || value === "") url.searchParams.delete(key);
      else url.searchParams.set(key, value);
    };
    set("q", query.trim() || null);
    set("group", group || null);
    set("cycles", cyclesOnly ? "1" : null);
    set("min", committedWeight !== defaultWeight ? String(committedWeight) : null);
    set("select", selected);
    set("edge", edgeKey);
    const next = `${url.pathname}${url.search}`;
    if (next !== `${window.location.pathname}${window.location.search}`) window.history.replaceState(null, "", next);
  }, [syncUrl, query, group, cyclesOnly, committedWeight, selected, edgeKey, defaultWeight]);

  const openModule = useCallback(
    (id: string) => router.push(withPersona(moduleHref(data.repo, id, data.snapshot || undefined), persona)),
    [router, data.repo, data.snapshot, persona],
  );
  const pickEdge = useCallback((id: string) => {
    const parsed = parseEdge(id.startsWith("e:") ? id.slice(2) : id);
    if (parsed) setEdge(parsed);
  }, []);
  const clear = useCallback(() => {
    setEdge(null);
    setSelected(null);
  }, []);

  const shownDetail = detail && detail.key === edgeKey ? detail : null;
  const panelNode = !edge ? (active ? byId.get(active) : undefined) : undefined;
  const hidden = data.edges.length - visibility.edges;
  const hasTone = (tone: "red" | "warn") => data.nodes.some((node) => node.findings > 0 && node.tone === tone);

  return (
    <div className="flex min-w-0 flex-col overflow-hidden rounded-lg bg-card shadow-card">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-border px-4 py-2.5" role="group" aria-label="Map controls">
        <label className="relative flex items-center max-sm:w-full">
          <span className="sr-only">Search modules</span>
          <Search className="pointer-events-none absolute left-3 size-3.5 text-muted-foreground" aria-hidden="true" />
          <Input
            type="search"
            value={query}
            placeholder="Search modules"
            onChange={(event) => {
              setQuery(event.target.value);
              setSelected(null);
            }}
            className="h-8 w-48 rounded-full pl-8 text-[13px] max-sm:w-full"
          />
        </label>
        {data.groups.length > 1 ? (
          <Select value={group || ALL_GROUPS} onValueChange={(next) => setGroup(next === ALL_GROUPS ? "" : next)}>
            <SelectTrigger size="sm" className="max-w-56 rounded-full text-[13px]" aria-label="Group">
              <span className="text-muted-foreground">Group:</span>
              <SelectValue />
            </SelectTrigger>
            <SelectContent position="popper" align="start" className="max-h-80">
              <SelectItem value={ALL_GROUPS}>all</SelectItem>
              {data.groups.map((name) => (
                <SelectItem key={name} value={name}>
                  {name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        ) : null}
        <div className="inline-flex items-center gap-2.5 text-[13px]">
          <span className="whitespace-nowrap text-muted-foreground" id={minLabel}>
            Min references
          </span>
          <Slider
            className="w-28"
            min={0}
            max={Math.max(0, data.weights.length - 1)}
            step={1}
            value={[minIndex]}
            onValueChange={([next]) => setMinIndex(next ?? 0)}
            onValueCommit={([next]) => setCommittedIndex(next ?? 0)}
            disabled={data.weights.length < 2}
            aria-labelledby={minLabel}
            thumbProps={{ "aria-labelledby": minLabel, "aria-valuetext": `${INT.format(minWeight)} ${minWeight === 1 ? "reference" : "references"}` }}
          />
          <output className="min-w-[3ch] rounded-full bg-muted px-2 py-0.5 text-center font-mono text-xs font-semibold text-foreground tabular-nums" aria-live="polite">
            {INT.format(minWeight)}
          </output>
        </div>
        <Button
          type="button"
          variant={cyclesOnly ? "default" : "secondary"}
          size="sm"
          aria-pressed={cyclesOnly}
          disabled={data.cycles.length === 0}
          onClick={() => setCyclesOnly((value) => !value)}
        >
          Cycles only
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={() => void flow.fitView({ ...fit, duration: 300 })} disabled={status !== "ready"}>
          Fit to view
        </Button>
        <span className="ml-auto font-mono text-xs whitespace-nowrap text-muted-foreground tabular-nums max-lg:ml-0" aria-live="polite">
          {visibility.nodes} of {data.nodes.length} modules · {INT.format(visibility.edges)} of {INT.format(data.edges.length)} edges
        </span>
      </div>

      {data.startWeight > 1 ? (
        <p className="border-b border-border bg-accent px-4 py-2 text-[13px] text-foreground">
          This graph has {INT.format(data.edges.length)} edges. The map starts at a minimum of {INT.format(data.startWeight)} references per edge, so the picture
          stays readable. Move the slider to the left to see weaker edges.
        </p>
      ) : null}

      <div className="grid min-w-0 grid-cols-[minmax(0,1fr)_300px] max-lg:grid-cols-1">
        <div className="flex min-w-0 flex-col">
          <div
            className={cn("relative w-full min-w-0 overflow-hidden", layout ? CANVAS_SIZE : CANVAS_LOADING)}
            style={layout ? { aspectRatio: `${Math.round(layout.width + 56)} / ${Math.round(layout.height + 88)}` } : undefined}
          >
            {status === "ready" ? (
              <FlowFrame<MapFlowNode, FlowEdgeType>
                nodes={nodes}
                edges={edges}
                nodeTypes={NODE_TYPES}
                edgeTypes={EDGE_TYPES}
                label={`Module graph with ${data.nodes.length} modules and ${data.edges.length} edges. The table below lists the same modules.`}
                nodeHint="Press Enter to open the module. Tab moves to the next module."
                edgeHint="Press Enter to show the references behind this edge."
                fit={fit}
                minimap={data.nodes.length > 40}
                onNodeClick={(_, node) => {
                  if (node.type === "card") openModule(node.id);
                }}
                onEdgeClick={(_, item) => pickEdge(item.id)}
                onPaneClick={clear}
                onNodeMouseEnter={(_, node) => {
                  if (node.type === "card") setHover(node.id);
                }}
                onNodeMouseLeave={() => setHover(null)}
                onNodeFocus={setFocused}
                onActivate={(kind, id) => (kind === "node" ? openModule(id) : pickEdge(id))}
                onEscape={clear}
              />
            ) : (
              <Skeleton className="absolute inset-4 rounded-lg" />
            )}
            {status === "loading" ? <p className={cn(STATE, DIM_TEXT)}>Laying out {data.nodes.length} modules</p> : null}
            {status === "failed" ? <p className={cn(STATE, DIM_TEXT)}>The graph could not be drawn. The table below lists all modules.</p> : null}
            {status === "ready" && needle && matches.length === 0 ? <p className={cn(STATE, DIM_TEXT)}>No module name contains &quot;{query.trim()}&quot;.</p> : null}
          </div>
          <LegendRow className="border-t border-border px-4 py-2.5">
            <LegendItem mark={<NodeSwatch />}>module</LegendItem>
            <LegendItem mark={<NodeSwatch tone={NODE_CYCLE} />}>in a cycle</LegendItem>
            {marked.size > 0 ? <LegendItem mark={<NodeSwatch tone={NODE_MARKED} />}>marked</LegendItem> : null}
            {hasTone("red") ? <LegendItem mark={<CounterSwatch tone="red" />}>findings, one in the first ten</LegendItem> : null}
            {hasTone("warn") ? <LegendItem mark={<CounterSwatch tone="warn" />}>lower-rank findings</LegendItem> : null}
            <LegendDivider />
            <LegendItem mark={<EdgeSwatch tone="plain" />}>uses · thicker: more references</LegendItem>
            {data.cycles.length > 0 ? <LegendItem mark={<EdgeSwatch tone="cycle" />}>edge in a cycle</LegendItem> : null}
            <LegendItem mark={<EdgeSwatch tone="selected" />}>selected edge</LegendItem>
          </LegendRow>
        </div>

        {/* On wide screens the panel scrolls inside the height of the canvas column, so opening a long edge
            detail never stretches the row, resizes the canvas and throws away the reader's zoom. */}
        <div className="relative min-w-0 border-border max-lg:border-t lg:border-l">
          <aside className="flex min-w-0 flex-col lg:absolute lg:inset-0 lg:overflow-y-auto" aria-label="Details">
            {edge ? (
              <SideBlock title="Edge" action={<CloseButton onClick={() => setEdge(null)} />}>
                <p className="font-mono text-[13px] font-semibold [overflow-wrap:anywhere]">
                  <AppLink href={moduleHref(data.repo, edge.src, data.snapshot || undefined)} className="text-primary hover:underline">
                    {edge.src}
                  </AppLink>
                  <span aria-label="depends on" className="text-muted-foreground"> → </span>
                  <AppLink href={moduleHref(data.repo, edge.dst, data.snapshot || undefined)} className="text-primary hover:underline">
                    {edge.dst}
                  </AppLink>
                </p>
                {visibility.kept ? <p className={DIM_TEXT}>The filters would hide this edge. It is shown because it is selected.</p> : null}
                {!shownDetail ? (
                  <p className={DIM_TEXT}>Loading the references</p>
                ) : shownDetail.stale ? (
                  <p className={DIM_TEXT}>The data of this snapshot changed after this page was loaded. Reload the page to see the references of this edge.</p>
                ) : !shownDetail.value ? (
                  <p className={DIM_TEXT}>The graph of this snapshot has no such edge.</p>
                ) : (
                  <>
                    <dl className="m-0 flex flex-col">
                      <Fact label="Weight">{INT.format(shownDetail.value.weight)} references</Fact>
                      <Fact label="Back edge">{shownDetail.value.reverseWeight > 0 ? `${INT.format(shownDetail.value.reverseWeight)} references` : "none"}</Fact>
                      <Fact label="Cycle">{shownDetail.value.inCycle ? "part of a cycle" : "no"}</Fact>
                    </dl>
                    <h4 className={cn(SIDE_TITLE, "mt-1")}>
                      Sample references
                      <span className="ml-1.5 font-mono font-normal text-muted-foreground tabular-nums">
                        {shownDetail.value.samples.length} of {INT.format(shownDetail.value.weight)}
                      </span>
                    </h4>
                    {shownDetail.value.samples.length === 0 ? (
                      <p className={DIM_TEXT}>The export holds no sample for this edge.</p>
                    ) : (
                      <ol className="m-0 flex list-none flex-col gap-2 p-0">
                        {shownDetail.value.samples.map((sample, index) => (
                          <li key={index} className="flex min-w-0 flex-col border-l-2 border-border-strong pl-2">
                            <span className="font-mono text-xs [overflow-wrap:anywhere]" title={sample.srcFile}>
                              {sample.url ? (
                                <a href={sample.url} target="_blank" rel="noreferrer" className="text-primary hover:underline">
                                  {sample.srcFile.split("/").at(-1)}
                                  {sample.line ? `:${sample.line}` : ""}
                                </a>
                              ) : (
                                <>
                                  {sample.srcFile.split("/").at(-1)}
                                  {sample.line ? `:${sample.line}` : ""}
                                </>
                              )}
                            </span>
                            <span className="text-xs text-muted-foreground [overflow-wrap:anywhere]" title={sample.dstFile}>
                              uses {sample.dstFile.split("/").at(-1)}
                              {sample.heuristic ? <em className="text-faint not-italic"> by heuristic</em> : null}
                            </span>
                          </li>
                        ))}
                      </ol>
                    )}
                    <p className="flex flex-wrap gap-x-3.5 gap-y-1">
                      <NoteLink repo={data.repo} id={shownDetail.value.graphNote}>
                        Graph note
                      </NoteLink>
                      <AppLink href={moduleHref(data.repo, edge.src, data.snapshot || undefined)} className={SIDE_LINK}>
                        All file edges of {edge.src}
                      </AppLink>
                    </p>
                  </>
                )}
              </SideBlock>
            ) : panelNode ? (
              <SideBlock title="Module" action={selected ? <CloseButton onClick={() => setSelected(null)} /> : undefined}>
                <p className="font-mono text-[13px] font-semibold [overflow-wrap:anywhere]">{panelNode.id}</p>
                <Facts node={panelNode} />
                <p>
                  <AppLink href={moduleHref(data.repo, panelNode.id, data.snapshot || undefined)} className={SIDE_LINK}>
                    Open the module
                  </AppLink>
                </p>
              </SideBlock>
            ) : (
              <SideBlock title="How to read">
                <p className={DIM_TEXT}>
                  Arrows point to the modules a module uses. Hover a module to see its neighbours, click it to open it. Click an edge to see the lines behind it.
                  Zoom with pinch or Ctrl/Cmd + scroll, drag to pan.
                </p>
              </SideBlock>
            )}

            <SideBlock title="Cycles" count={data.cycles.length}>
              {data.cycles.length === 0 ? (
                <p className={DIM_TEXT}>No cycle between modules.</p>
              ) : (
                <ol className="m-0 flex list-none flex-col gap-3 p-0">
                  {data.cycles.slice(0, 8).map((members, index) => (
                    <li key={index} className="flex flex-col gap-0.5 border-l-[3px] border-destructive pl-2">
                      <span className="font-mono text-[11px] text-faint">{members.length} modules</span>
                      <span className="flex flex-wrap gap-x-2.5 gap-y-0.5">
                        {members.slice(0, 12).map((name) => (
                          <AppLink key={name} href={moduleHref(data.repo, name, data.snapshot || undefined)} className={MEMBER_LINK}>
                            {name}
                          </AppLink>
                        ))}
                        {members.length > 12 ? <span className="text-xs text-muted-foreground">+{members.length - 12}</span> : null}
                      </span>
                      <AppLink href={mapHref(data.repo, { snapshot: data.snapshot || undefined, highlight: members.slice(0, 40) })} className="text-xs text-primary hover:underline">
                        Mark in the map
                      </AppLink>
                    </li>
                  ))}
                  {data.cycles.length > 8 ? <li className={DIM_TEXT}>{data.cycles.length - 8} more cycles</li> : null}
                </ol>
              )}
            </SideBlock>

            {highlight.length > 0 ? (
              <SideBlock title="Marked">
                <p className="flex flex-wrap gap-x-2.5 gap-y-0.5">
                  {highlight.map((name) =>
                    byId.has(name) ? (
                      <AppLink key={name} href={moduleHref(data.repo, name, data.snapshot || undefined)} className={MEMBER_LINK}>
                        {name}
                      </AppLink>
                    ) : (
                      <span key={name} className="font-mono text-xs text-muted-foreground" title="Not a module of this snapshot">
                        {name}
                      </span>
                    ),
                  )}
                </p>
              </SideBlock>
            ) : null}

            {hidden > 0 ? (
              <p className={cn(DIM_TEXT, "p-4")}>
                {INT.format(hidden)} {hidden === 1 ? "edge is" : "edges are"} hidden by the filters.
              </p>
            ) : null}
          </aside>
        </div>
      </div>
    </div>
  );
}
