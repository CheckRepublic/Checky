"use client";

import { ReactFlowProvider, type EdgeTypes, type NodeTypes } from "@xyflow/react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import { FlowEdge, type FlowEdgeType } from "@/components/flow/FlowEdge";
import { FlowFrame } from "@/components/flow/FlowFrame";
import { elkOptions, layoutGraph, type LayoutBox, type LayoutResult } from "@/components/flow/layout";
import { EdgeSwatch, LegendDivider, LegendItem, LegendRow, NodeSwatch } from "@/components/flow/Legend";
import { NODE_REMOVED, NODE_SELECTED, edgeWidth, type EdgeTone } from "@/components/flow/marks";
import { CARD_WRAPPER, CARD_Z, CardNode, type CardNodeType } from "@/components/flow/nodes";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

export interface OrgMapNode {
  repo: string;
  title: string;
  loc: number;
  findings: number;
  /** The repo has a page of its own. */
  linked: boolean;
  /** The summary could not read the repo. */
  failed: boolean;
}

export interface OrgMapEdge {
  /** Id of the row in the table below the canvas. The edge on the canvas gets another id, as ids are unique in the document. */
  id: string;
  src: string;
  dst: string;
  /** "Java imports", "npm dependency" ... */
  kind: string;
  weight: number;
  testOnly: boolean;
}

interface OrgMapCanvasProps {
  nodes: readonly OrgMapNode[];
  edges: readonly OrgMapEdge[];
}

/** The search param of the selected repository. */
export const REPO_PARAM = "repo";

const NODE_TYPES: NodeTypes = { card: CardNode };
const EDGE_TYPES: EdgeTypes = { flow: FlowEdge };

// Fixed options, so the same summary gives the same picture. The edges are drawn along ELK's orthogonal
// routes, which run between the cards. The spacing leaves room for those channels, so a link never
// passes under a card it has nothing to do with.
const LAYOUT = elkOptions({
  "elk.algorithm": "layered",
  "elk.direction": "RIGHT",
  "elk.edgeRouting": "ORTHOGONAL",
  "elk.randomSeed": 1,
  "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES",
  "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
  "elk.layered.spacing.nodeNodeBetweenLayers": 64,
  "elk.layered.spacing.edgeNodeBetweenLayers": 24,
  "elk.layered.spacing.edgeEdgeBetweenLayers": 10,
  "elk.spacing.nodeNode": 36,
  "elk.spacing.edgeNode": 18,
  "elk.spacing.edgeEdge": 10,
  "elk.spacing.componentComponent": 48,
  "elk.padding": "[top=16,left=16,bottom=16,right=16]",
});

/** Three card sizes by lines of code, as on the module map, so size hints at weight without a scale to read. */
const STEP_WIDTH = [168, 188, 208] as const;
const STEP_HEIGHT = [50, 56, 62] as const;
const CHAR = 7.9;
const MAX_WIDTH = 280;
// The fit stops at a zoom where the 13px card titles still read as about 10px; a larger org is panned
// instead of shrunk to unreadable cards.
const FIT = { padding: { top: 28, left: 28, right: 28, bottom: 60 }, maxZoom: 1.2, minZoom: 0.75 };
const CANVAS_SIZE = {
  small: "min-h-[260px] max-h-[440px] md:min-h-[320px] md:max-h-[max(480px,calc(100vh-18rem))]",
  large: "min-h-[420px] max-h-[560px] md:min-h-[520px] md:max-h-[max(640px,calc(100vh-14rem))]",
};
/** More repositories than this get the taller canvas. */
const LARGE = 8;
const COMPACT = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
const STATE = "absolute top-1/2 left-1/2 z-10 -translate-x-1/2 -translate-y-1/2 rounded-full bg-card px-3 py-1.5 text-center text-[13px] text-muted-foreground shadow-card";

const EDGE_PREFIX = "e:";
const edgeId = (link: OrgMapEdge) => `${EDGE_PREFIX}${link.id}`;

// What the selected repo uses is blue, what uses it the darker neutral; the legend names both.
const USES: EdgeTone = "selected";
const USED_BY: EdgeTone = "near";

const plural = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`;

/** Marks one row of the evidence table: scrolled to, focused, and highlighted until another edge is chosen. */
function markRow(rowId: string): boolean {
  const row = document.getElementById(rowId);
  if (!row) return false;
  for (const other of document.querySelectorAll("[data-marked]")) other.removeAttribute("data-marked");
  row.setAttribute("data-marked", "");
  row.scrollIntoView({ behavior: "smooth", block: "center" });
  row.focus({ preventScroll: true });
  row.animate?.([{ backgroundColor: "color-mix(in oklab, var(--primary) 22%, transparent)" }, { backgroundColor: "transparent" }], { duration: 1600, easing: "ease-out" });
  return true;
}

/**
 * The repos of an org as cards and their dependencies as weighted edges. A card selects its repo
 * (the `repo` search param, so the choice can be shared and Back undoes it); an edge points to its row
 * of evidence below.
 */
export function OrgMapCanvas(props: OrgMapCanvasProps) {
  return (
    <ReactFlowProvider>
      <OrgMapFlow {...props} />
    </ReactFlowProvider>
  );
}

function OrgMapFlow({ nodes: repos, edges: links }: OrgMapCanvasProps) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const wanted = params.get(REPO_PARAM);
  const selected = wanted && repos.some((repo) => repo.repo === wanted) ? wanted : null;
  const [layout, setLayout] = useState<LayoutResult | null>(null);
  const [failed, setFailed] = useState(false);
  const [hover, setHover] = useState<string | null>(null);
  // A row the table did not hold yet: an edge outside the selection clears it first, and the row shows up after the render.
  const pending = useRef<string | null>(null);

  const sizes = useMemo(() => {
    const max = Math.max(1, ...repos.map((repo) => repo.loc));
    return new Map(
      repos.map((repo) => {
        const share = repo.loc / max;
        const step = share >= 0.45 ? 2 : share >= 0.12 ? 1 : 0;
        return [repo.repo, { width: Math.min(MAX_WIDTH, Math.max(STEP_WIDTH[step], Math.ceil(repo.title.length * CHAR + 48))), height: STEP_HEIGHT[step] }];
      }),
    );
  }, [repos]);

  // Every change of the selection renders the page again on the server, which hands the canvas new but
  // equal arrays. The layout reads its input from this text, so it runs once per graph, not once per click.
  const graphKey = JSON.stringify({
    boxes: repos.map((repo) => ({ id: repo.repo, ...(sizes.get(repo.repo) ?? { width: STEP_WIDTH[0], height: STEP_HEIGHT[0] }) })),
    edges: links.map((link) => ({ id: edgeId(link), source: link.src, target: link.dst })),
  });

  useEffect(() => {
    let cancelled = false;
    const { boxes, edges: lines } = JSON.parse(graphKey) as { boxes: LayoutBox[]; edges: { id: string; source: string; target: string }[] };
    layoutGraph({ boxes, edges: lines, options: LAYOUT })
      .then((result) => {
        if (!cancelled) setLayout(result);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [graphKey]);

  useEffect(() => {
    if (pending.current && markRow(pending.current)) pending.current = null;
  }, [params]);

  // Hover shows a neighbourhood without direction; the selection shows which way each link goes.
  const focus = hover ?? selected;
  const near = useMemo(() => {
    const keep = new Set<string>();
    if (!focus) return keep;
    keep.add(focus);
    for (const link of links) if (link.src === focus || link.dst === focus) keep.add(link.src).add(link.dst);
    return keep;
  }, [focus, links]);

  const nodes = useMemo<CardNodeType[]>(() => {
    if (!layout) return [];
    return repos.flatMap((repo) => {
      const position = layout.positions.get(repo.repo);
      const size = sizes.get(repo.repo);
      if (!position || !size) return [];
      const facts = [repo.loc > 0 ? `${COMPACT.format(repo.loc)} lines` : null, repo.failed ? "not read" : plural(repo.findings, "finding", "findings")].filter(Boolean).join(" · ");
      return [
        {
          id: repo.repo,
          type: "card" as const,
          position,
          width: size.width,
          height: size.height,
          className: cn(CARD_WRAPPER, "cursor-pointer"),
          zIndex: CARD_Z,
          ariaLabel: `${repo.title}: ${facts}${selected === repo.repo ? ", selected" : ""}`,
          data: {
            title: repo.title,
            subtitle: facts,
            tone: cn(repo.failed && NODE_REMOVED, selected === repo.repo && NODE_SELECTED),
            faded: focus !== null && !near.has(repo.repo),
          },
        },
      ];
    });
  }, [repos, layout, sizes, focus, near, selected]);

  const edges = useMemo<FlowEdgeType[]>(() => {
    if (!layout) return [];
    const max = Math.max(2, ...links.map((link) => link.weight));
    const titleOf = new Map(repos.map((repo) => [repo.repo, repo.title]));
    return links.map((link) => {
      const touched = focus !== null && (link.src === focus || link.dst === focus);
      const directed = hover === null && selected !== null && touched;
      const tone: EdgeTone = directed ? (link.src === selected ? USES : USED_BY) : touched ? "near" : "plain";
      const title = `${titleOf.get(link.src) ?? link.src} uses ${titleOf.get(link.dst) ?? link.dst}: ${link.weight} ${link.kind}${link.testOnly ? ", in tests only" : ""}`;
      return {
        id: edgeId(link),
        type: "flow" as const,
        source: link.src,
        target: link.dst,
        className: "cursor-pointer",
        ariaLabel: title,
        zIndex: touched ? 2 : 1,
        data: {
          tone,
          width: edgeWidth(link.weight, max),
          faded: focus !== null && !touched,
          title,
          dashed: link.testOnly,
          points: layout.routes.get(edgeId(link)),
        },
      };
    });
  }, [repos, links, layout, hover, selected, focus]);

  /** The same address with another selection; every other param (persona, ...) stays. */
  const hrefWith = (repo: string | null) => {
    const next = new URLSearchParams(params.toString());
    if (repo) next.set(REPO_PARAM, repo);
    else next.delete(REPO_PARAM);
    const text = next.toString();
    return text ? `${pathname}?${text}` : pathname;
  };
  const select = (id: string) => router.push(hrefWith(selected === id ? null : id), { scroll: false });

  // The evidence of an edge is a row of the table below; the canvas only points to it.
  const openEdge = (id: string) => {
    const rowId = id.startsWith(EDGE_PREFIX) ? id.slice(EDGE_PREFIX.length) : id;
    if (markRow(rowId)) return;
    pending.current = rowId;
    router.push(hrefWith(null), { scroll: false });
  };

  const selectedTitle = repos.find((repo) => repo.repo === selected)?.title;
  const height = repos.length > LARGE ? CANVAS_SIZE.large : CANVAS_SIZE.small;

  return (
    <div className="flex min-w-0 flex-col overflow-hidden rounded-lg bg-card shadow-card">
      <div className={cn("relative w-full min-w-0 overflow-hidden", height)} style={layout ? { aspectRatio: `${Math.round(layout.width + 56)} / ${Math.round(layout.height + 88)}` } : { height: 320 }}>
        {layout ? (
          <FlowFrame<CardNodeType, FlowEdgeType>
            nodes={nodes}
            edges={edges}
            nodeTypes={NODE_TYPES}
            edgeTypes={EDGE_TYPES}
            label={`Repositories of the organisation: ${repos.length} repositories and ${links.length} links between them. The table below lists the same links.`}
            nodeHint="Press Enter or Space to select the repository and show its links."
            edgeHint="Press Enter to show the evidence of this link in the table below."
            fit={FIT}
            nodesFirst
            spaceActivates
            onNodeClick={(_, node) => select(node.id)}
            onEdgeClick={(_, edge) => openEdge(edge.id)}
            onNodeMouseEnter={(_, node) => setHover(node.id)}
            onNodeMouseLeave={() => setHover(null)}
            onActivate={(kind, id) => (kind === "node" ? select(id) : openEdge(id))}
            onEscape={() => setHover(null)}
          />
        ) : (
          <Skeleton className="absolute inset-4 rounded-lg" />
        )}
        {!layout && !failed ? <p className={STATE}>Laying out {plural(repos.length, "repository", "repositories")}</p> : null}
        {failed ? <p className={STATE}>The map could not be drawn. The tables below list the same repositories and links.</p> : null}
      </div>
      <LegendRow className="border-t border-border px-4 py-2.5">
        <LegendItem mark={<NodeSwatch />}>repository · larger: more lines</LegendItem>
        {repos.some((repo) => repo.failed) ? <LegendItem mark={<NodeSwatch tone={NODE_REMOVED} />}>not read by the summary</LegendItem> : null}
        <LegendDivider />
        {selectedTitle ? (
          <>
            <LegendItem mark={<EdgeSwatch tone={USES} />}>{selectedTitle} uses</LegendItem>
            <LegendItem mark={<EdgeSwatch tone={USED_BY} />}>uses {selectedTitle}</LegendItem>
          </>
        ) : (
          <LegendItem mark={<EdgeSwatch tone="plain" />}>uses · thicker: more references</LegendItem>
        )}
        {links.some((link) => link.testOnly) ? <LegendItem mark={<EdgeSwatch tone="plain" dashed />}>only in tests</LegendItem> : null}
      </LegendRow>
    </div>
  );
}
