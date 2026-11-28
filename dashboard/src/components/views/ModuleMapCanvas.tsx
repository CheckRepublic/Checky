"use client";

import type cytoscape from "cytoscape";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";

import { AppLink } from "@/components/AppLink";
import { NoteLink } from "@/components/NoteLink";
import { mapHref, moduleHref } from "@/lib/links";
import { PERSONA_PARAM, parsePersona, withPersona } from "@/lib/persona";

import styles from "./ModuleMap.module.css";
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

const INT = new Intl.NumberFormat("en-US");

// The layout is fixed: the same graph gives the same picture in every run and at every window size.
const ELK_OPTIONS = {
  algorithm: "layered",
  aspectRatio: 1.6,
  "elk.direction": "RIGHT",
  "elk.randomSeed": 1,
  "elk.hierarchyHandling": "INCLUDE_CHILDREN",
  "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES",
  "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
  "elk.layered.layering.strategy": "COFFMAN_GRAHAM",
  "elk.layered.thoroughness": 12,
  "elk.layered.spacing.nodeNodeBetweenLayers": 68,
  "elk.spacing.nodeNode": 26,
  "elk.spacing.componentComponent": 48,
  // The edges are drawn as straight lines by Cytoscape, so the layout reserves no room for edge routes.
  "elk.spacing.edgeNode": 2,
  "elk.spacing.edgeEdge": 1,
  "elk.layered.spacing.edgeNodeBetweenLayers": 2,
  "elk.layered.spacing.edgeEdgeBetweenLayers": 1,
  "elk.padding": "[top=34,left=18,bottom=18,right=18]",
};

let elkRegistered = false;

/** Below this zoom only the largest and the active modules show their name, in a size that stays readable. */
const FAR_ZOOM = 0.6;
const MAJOR_LABELS = 14;
const LABEL_SIZE = 13;
const MAX_FIT_ZOOM = 1.25;
/** A long module name wraps at this width, so it does not push the layers apart. */
const LABEL_WIDTH = 118;

/** Brings everything that is shown into view. A few modules are not blown up to fill the canvas. */
function fitView(cy: cytoscape.Core): void {
  const shown = cy.elements(":visible");
  cy.fit(shown, 28);
  if (cy.zoom() > MAX_FIT_ZOOM) {
    cy.zoom(MAX_FIT_ZOOM);
    cy.center(shown);
  }
}

/** Names of modules by zoom level: all of them when close, the important ones when the whole graph is in view. */
function applyLabels(cy: cytoscape.Core): void {
  const zoom = cy.zoom();
  const far = zoom < FAR_ZOOM;
  const size = far ? Math.min(36, Math.round(12 / zoom)) : LABEL_SIZE;
  cy.batch(() => {
    cy.nodes(".module").forEach((node) => {
      const show = !far || node.hasClass("major") || node.hasClass("sel") || node.hasClass("hl") || node.hasClass("lit");
      node.style({
        "text-opacity": show ? 1 : 0,
        "font-size": show ? size : LABEL_SIZE,
        "text-max-width": `${Math.round((LABEL_WIDTH * (show ? size : LABEL_SIZE)) / LABEL_SIZE)}px`,
        "z-index": show && far ? 20 : 10,
      });
    });
    cy.nodes(".group").style("font-size", far ? Math.min(40, Math.round(13 / zoom)) : 12);
  });
}

function parseEdge(value: string | undefined): EdgeRef | null {
  if (!value) return null;
  const at = value.indexOf("->");
  if (at <= 0 || at + 2 >= value.length) return null;
  return { src: value.slice(0, at), dst: value.slice(at + 2) };
}

function readTokens(element: HTMLElement) {
  const computed = getComputedStyle(element);
  const token = (name: string, fallback: string) => computed.getPropertyValue(name).trim() || fallback;
  return {
    font: computed.fontFamily || "sans-serif",
    fg: token("--fg", "#0f172a"),
    muted: token("--muted", "#475569"),
    faint: token("--faint", "#64748b"),
    line: token("--line", "#cbd5e1"),
    lineSoft: token("--line-soft", "#e2e8f0"),
    panel: token("--panel", "#ffffff"),
    panel2: token("--panel-2", "#f6f8fb"),
    det: token("--det", "#0369a1"),
    detBg: token("--det-bg", "#e0f2fe"),
    out: token("--out", "#be123c"),
    outBg: token("--out-bg", "#ffe4e6"),
    warn: token("--warn", "#c2410c"),
  };
}

function buildStyle(t: ReturnType<typeof readTokens>): cytoscape.StylesheetJson {
  return [
    {
      selector: "node.module",
      style: {
        shape: "ellipse",
        width: "data(size)",
        height: "data(size)",
        "background-color": t.panel,
        "border-width": 1.5,
        "border-color": t.faint,
        label: "data(label)",
        "text-wrap": "wrap",
        "text-max-width": `${LABEL_WIDTH}px`,
        "line-height": 1.05,
        "font-family": t.font,
        "font-size": 13,
        color: t.fg,
        "text-valign": "bottom",
        "text-margin-y": 4,
        "text-background-color": t.panel2,
        "text-background-opacity": 0.85,
        "text-background-padding": "2px",
        "text-background-shape": "roundrectangle",
        "min-zoomed-font-size": 6,
        "z-index": 10,
      },
    },
    { selector: "node.module.cycle", style: { "border-color": t.out, "border-width": 3, "background-color": t.outBg } },
    {
      selector: "node.module.hl",
      style: { "underlay-color": t.det, "underlay-opacity": 0.28, "underlay-padding": 7, "underlay-shape": "ellipse", "border-color": t.det, "border-width": 3 },
    },
    { selector: "node.module.cycle.hl", style: { "border-color": t.out } },
    { selector: "node.module.sel", style: { "border-color": t.fg, "border-width": 3.5, "font-weight": 600 } },
    {
      selector: "node.group",
      style: {
        shape: "round-rectangle",
        "background-color": t.panel2,
        "background-opacity": 0.7,
        "border-width": 1,
        "border-style": "dashed",
        "border-color": t.line,
        label: "data(label)",
        "font-family": t.font,
        "font-size": 12,
        "font-weight": 600,
        color: t.muted,
        "text-valign": "top",
        "text-halign": "center",
        "text-margin-y": 18,
        "text-transform": "uppercase",
        padding: "18px",
        events: "no",
      },
    },
    {
      selector: "node.badge",
      style: {
        shape: "round-rectangle",
        width: "data(width)",
        height: 18,
        "background-color": t.faint,
        "border-width": 1.5,
        "border-color": t.panel,
        label: "data(label)",
        "font-family": t.font,
        "font-size": 11.5,
        "font-weight": 700,
        color: t.panel,
        "text-valign": "center",
        "text-halign": "center",
        "z-index": 30,
        events: "no",
      },
    },
    { selector: "node.badge.red", style: { "background-color": t.out } },
    { selector: "node.badge.warn", style: { "background-color": t.warn } },
    {
      selector: "edge",
      style: {
        width: "data(width)",
        "line-color": t.faint,
        "line-opacity": 0.5,
        "curve-style": "bezier",
        "control-point-step-size": 34,
        "target-arrow-shape": "triangle",
        "target-arrow-color": t.faint,
        "arrow-scale": 0.9,
        "z-index": 1,
      },
    },
    { selector: "edge.cycle", style: { "line-color": t.out, "target-arrow-color": t.out, "line-opacity": 0.6 } },
    { selector: "edge.near", style: { "line-color": t.fg, "target-arrow-color": t.fg, "line-opacity": 0.9 } },
    { selector: "edge.cycle.near", style: { "line-color": t.out, "target-arrow-color": t.out, "line-opacity": 1 } },
    {
      selector: "edge.sel",
      style: { "line-color": t.det, "target-arrow-color": t.det, "line-opacity": 1, "underlay-color": t.det, "underlay-opacity": 0.2, "underlay-padding": 4 },
    },
    { selector: ".dim", style: { opacity: 0.14 } },
    { selector: "node.group.dim", style: { opacity: 0.5 } },
    { selector: ".gone", style: { display: "none" } },
  ] as unknown as cytoscape.StylesheetJson;
}

function Facts({ node }: { node: MapNode }) {
  return (
    <dl className={styles.facts}>
      <div>
        <dt>Group</dt>
        <dd>{node.group || "none"}</dd>
      </div>
      <div>
        <dt>Files</dt>
        <dd className="num">{INT.format(node.files)}</dd>
      </div>
      <div>
        <dt>Lines of code</dt>
        <dd className="num">{INT.format(node.loc)}</dd>
      </div>
      <div>
        <dt>Used by</dt>
        <dd className="num">{node.fanIn} modules</dd>
      </div>
      <div>
        <dt>Uses</dt>
        <dd className="num">{node.fanOut} modules</dd>
      </div>
      <div>
        <dt>Cycle</dt>
        <dd>{node.cycle === -1 ? "no" : "yes"}</dd>
      </div>
      <div>
        <dt>Findings</dt>
        <dd className="num">{node.findings}</dd>
      </div>
    </dl>
  );
}

/** The interactive part of the module map: Cytoscape canvas, controls and the panel next to it. */
export function ModuleMapCanvas({ data, highlight, initial, syncUrl = false }: ModuleMapCanvasProps) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const persona = parsePersona(searchParams.get(PERSONA_PARAM));
  const personaRef = useRef(persona);
  const container = useRef<HTMLDivElement>(null);
  const cyRef = useRef<cytoscape.Core | null>(null);
  const controlsId = useId();
  /** True until the first fit after the layout, which also covers filters set from the address. */
  const initialFit = useRef(true);

  const byId = useMemo(() => new Map(data.nodes.map((node) => [node.id, node])), [data]);
  const startIndex = useMemo(() => {
    const wanted = initial?.min ?? data.startWeight;
    const index = data.weights.findIndex((weight) => weight >= wanted);
    return index === -1 ? Math.max(0, data.weights.length - 1) : index;
  }, [data, initial?.min]);

  const [status, setStatus] = useState<Status>("loading");
  const [query, setQuery] = useState(initial?.q ?? "");
  const [group, setGroup] = useState(initial?.group && data.groups.includes(initial.group) ? initial.group : "");
  const [minIndex, setMinIndex] = useState(startIndex);
  const [cyclesOnly, setCyclesOnly] = useState(initial?.cycles === true && data.cycles.length > 0);
  const [selected, setSelected] = useState<string | null>(initial?.select && byId.has(initial.select) ? initial.select : null);
  const [edge, setEdge] = useState<EdgeRef | null>(parseEdge(initial?.edge));
  const [hover, setHover] = useState<string | null>(null);
  const [detail, setDetail] = useState<{ key: string; value: EdgeDetail | null; stale?: boolean } | null>(null);

  const minWeight = data.weights[minIndex] ?? 1;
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
    return { nodeShown, edgeShown, nodes: nodeShown.filter(Boolean).length, edges, kept };
  }, [data, group, cyclesOnly, minWeight, edge]);

  useEffect(() => {
    personaRef.current = persona;
  }, [persona]);

  // Build the graph once per data set. Filters below only hide elements, so the layout never moves.
  useEffect(() => {
    const element = container.current;
    if (!element) return;
    let cancelled = false;
    let cy: cytoscape.Core | null = null;
    let observer: ResizeObserver | null = null;
    const scheme = window.matchMedia("(prefers-color-scheme: dark)");
    const restyle = () => cy?.style(buildStyle(readTokens(element)));

    (async () => {
      // The layout counts the width of each name. It must not start before the font is there,
      // or the picture would depend on how fast the font arrived.
      const family = getComputedStyle(element).fontFamily;
      const fonts = [400, 600, 700].map((weight) => document.fonts.load(`${weight} ${LABEL_SIZE}px ${family}`).catch(() => undefined));
      const [{ default: create }, { default: elk }] = await Promise.all([import("cytoscape"), import("cytoscape-elk"), document.fonts.ready, ...fonts]);
      if (cancelled) return;
      if (!elkRegistered) {
        create.use(elk);
        elkRegistered = true;
      }

      const sizeOf = (node: MapNode) => (data.nodes.some((other) => other.loc > 0) ? node.loc : node.files);
      const maxSize = Math.max(1, ...data.nodes.map(sizeOf));
      const maxWeight = Math.max(2, ...data.edges.map((item) => item[2]));
      const elements: cytoscape.ElementDefinition[] = [];
      if (data.boxed) {
        for (const name of data.groups) elements.push({ group: "nodes", data: { id: `g:${name}`, label: name }, classes: "group" });
      }
      // The largest modules keep their name when the whole graph is in view.
      const major = new Set(
        [...data.nodes]
          .sort((x, y) => sizeOf(y) - sizeOf(x) || x.id.localeCompare(y.id))
          .slice(0, MAJOR_LABELS)
          .map((node) => node.id),
      );
      for (const node of data.nodes) {
        elements.push({
          group: "nodes",
          data: {
            id: node.id,
            // A zero-width space after a separator lets a long name wrap there.
            label: node.id.replace(/([-._/])/g, "$1\u200b"),
            parent: data.boxed && node.group ? `g:${node.group}` : undefined,
            size: Math.round(26 + 50 * Math.sqrt(sizeOf(node) / maxSize)),
          },
          classes: `module${node.cycle === -1 ? "" : " cycle"}${major.has(node.id) ? " major" : ""}`,
        });
      }
      for (const [src, dst, weight] of data.edges) {
        const a = data.nodes[src];
        const b = data.nodes[dst];
        if (!a || !b) continue;
        elements.push({
          group: "edges",
          data: { id: `e:${a.id}->${b.id}`, source: a.id, target: b.id, weight, width: Number((1 + (3.2 * Math.log(weight)) / Math.log(maxWeight)).toFixed(2)) },
          classes: a.cycle !== -1 && a.cycle === b.cycle ? "cycle" : undefined,
        });
      }

      cy = create({
        container: element,
        elements,
        style: buildStyle(readTokens(element)),
        minZoom: 0.12,
        maxZoom: 2.6,
        autoungrabify: true,
        boxSelectionEnabled: false,
        layout: { name: "preset" },
      });
      cyRef.current = cy;
      const graph = cy;

      graph.on("mouseover", "node.module", (event) => {
        element.style.cursor = "pointer";
        setHover(event.target.id());
      });
      graph.on("mouseout", "node.module", () => {
        element.style.cursor = "";
        setHover(null);
      });
      graph.on("mouseover", "edge", () => {
        element.style.cursor = "pointer";
      });
      graph.on("mouseout", "edge", () => {
        element.style.cursor = "";
      });
      graph.on("tap", "node.module", (event) => {
        router.push(withPersona(moduleHref(data.repo, event.target.id(), data.snapshot || undefined), personaRef.current));
      });
      graph.on("tap", "edge", (event) => {
        setEdge({ src: event.target.data("source"), dst: event.target.data("target") });
      });
      graph.on("tap", (event) => {
        if (event.target === graph) {
          setEdge(null);
          setSelected(null);
        }
      });
      let frame = 0;
      graph.on("zoom", () => {
        cancelAnimationFrame(frame);
        frame = requestAnimationFrame(() => {
          if (!cancelled) applyLabels(graph);
        });
      });

      // Many modules use only one or two central modules. Without a bound they would all sit in one long layer.
      const groupSizes = new Map<string, number>();
      for (const node of data.nodes) {
        const key = data.boxed ? node.group : "";
        groupSizes.set(key, (groupSizes.get(key) ?? 0) + 1);
      }
      const layerBound = Math.max(5, Math.ceil(Math.sqrt(Math.max(...groupSizes.values())) * 1.3));

      const elkOptions = { ...ELK_OPTIONS, "elk.layered.layering.coffmanGraham.layerBound": layerBound };

      // Weak edges are left out of the layout of a large graph. They are drawn when the slider goes down.
      const layoutElements = graph.nodes().union(graph.edges().filter((item) => item.data("weight") >= data.startWeight));
      const layout = layoutElements.layout({
        name: "elk",
        nodeDimensionsIncludeLabels: true,
        fit: false,
        animate: false,
        elk: elkOptions,
        // ELK reads the options of a nested graph from its parent node, so every group gets them too.
        nodeLayoutOptions: (node: cytoscape.NodeSingular) => (node.isParent() ? elkOptions : undefined),
      } as unknown as cytoscape.LayoutOptions);
      layout.one("layoutstop", () => {
        if (cancelled) return;
        // Badges are placed after the layout, at the upper right of their module.
        for (const node of data.nodes) {
          if (node.findings === 0) continue;
          const host = graph.getElementById(node.id);
          const position = host.position();
          const radius = host.width() / 2;
          const label = String(node.findings);
          graph.add({
            group: "nodes",
            data: { id: `b:${node.id}`, host: node.id, label, width: 12 + label.length * 7 },
            position: { x: position.x + radius * 0.74, y: position.y - radius * 0.74 },
            classes: `badge ${node.tone ?? "muted"}`,
          });
        }
        fitView(graph);
        setStatus("ready");
      });
      layout.run();

      observer = new ResizeObserver(() => graph.resize());
      observer.observe(element);
      scheme.addEventListener("change", restyle);
    })().catch(() => {
      if (!cancelled) setStatus("failed");
    });

    return () => {
      cancelled = true;
      observer?.disconnect();
      scheme.removeEventListener("change", restyle);
      cy?.destroy();
      cyRef.current = null;
    };
  }, [data, router]);

  // Apply filters, search, highlight and selection as classes.
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy || status !== "ready") return;
    const shownNode = new Map(data.nodes.map((node, index) => [node.id, visibility.nodeShown[index] === true]));
    const active = hover ?? pinned;
    const marked = new Set(highlight);
    const found = new Set(matches);
    const edgeId = edge ? `e:${edge.src}->${edge.dst}` : null;

    cy.batch(() => {
      cy.elements().removeClass("gone dim near sel hl lit");
      cy.nodes(".module").forEach((node) => {
        if (!shownNode.get(node.id())) node.addClass("gone");
        if (marked.has(node.id())) node.addClass("hl");
        if (node.id() === pinned) node.addClass("sel");
      });
      cy.nodes(".badge").forEach((node) => {
        if (!shownNode.get(node.data("host"))) node.addClass("gone");
      });
      cy.nodes(".group").forEach((node) => {
        if (node.children().filter((child) => !child.hasClass("gone")).empty()) node.addClass("gone");
      });
      data.edges.forEach(([src, dst], index) => {
        const a = data.nodes[src];
        const b = data.nodes[dst];
        if (!a || !b || visibility.edgeShown[index]) return;
        cy.getElementById(`e:${a.id}->${b.id}`).addClass("gone");
      });

      const keep = new Set<string>();
      let dimming = false;
      if (active && shownNode.get(active)) {
        dimming = true;
        keep.add(active);
        cy.getElementById(active)
          .connectedEdges()
          .forEach((item) => {
            if (item.hasClass("gone")) return;
            item.addClass("near");
            keep.add(item.data("source"));
            keep.add(item.data("target"));
          });
      } else if (edge && edgeId && cy.getElementById(edgeId).nonempty()) {
        dimming = true;
        keep.add(edge.src);
        keep.add(edge.dst);
      } else if (found.size > 0) {
        dimming = true;
        found.forEach((id) => keep.add(id));
      }
      if (edgeId) cy.getElementById(edgeId).addClass("sel");

      if (dimming) {
        cy.nodes(".module").forEach((node) => {
          node.addClass(keep.has(node.id()) ? "lit" : "dim");
        });
        cy.nodes(".badge").forEach((node) => {
          if (!keep.has(node.data("host"))) node.addClass("dim");
        });
        cy.edges().forEach((item) => {
          if (!item.hasClass("near") && !item.hasClass("sel")) item.addClass("dim");
        });
      }
    });
    applyLabels(cy);
  }, [data, status, visibility, hover, pinned, edge, matches, highlight]);

  // A filter that removes modules changes what is worth looking at, so the view is fitted again. The positions stay.
  const fitted = useRef(`${group}|${cyclesOnly}`);
  useEffect(() => {
    const cy = cyRef.current;
    const key = `${group}|${cyclesOnly}`;
    if (!cy || status !== "ready") return;
    if (fitted.current === key && !(initialFit.current && key !== "|false")) return;
    initialFit.current = false;
    fitted.current = key;
    fitView(cy);
  }, [status, group, cyclesOnly, visibility]);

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
    set("min", minWeight !== data.startWeight ? String(minWeight) : null);
    set("select", selected);
    set("edge", edgeKey);
    const next = `${url.pathname}${url.search}`;
    if (next !== `${window.location.pathname}${window.location.search}`) window.history.replaceState(null, "", next);
  }, [syncUrl, query, group, cyclesOnly, minWeight, selected, edgeKey, data.startWeight]);

  const fit = useCallback(() => {
    const cy = cyRef.current;
    if (cy) fitView(cy);
  }, []);

  const shownDetail = detail && detail.key === edgeKey ? detail : null;
  const panelNode = !edge ? (hover ? byId.get(hover) : pinned ? byId.get(pinned) : undefined) : undefined;
  const hidden = data.edges.length - visibility.edges;

  return (
    <div className={styles.map}>
      <div className={styles.controls} role="group" aria-label="Map controls">
        <label className={styles.control}>
          <span>Search</span>
          <input
            type="search"
            value={query}
            placeholder="module name"
            onChange={(event) => {
              setQuery(event.target.value);
              setSelected(null);
            }}
            className={styles.input}
          />
        </label>
        {data.groups.length > 1 ? (
          <label className={styles.control}>
            <span>Group</span>
            <select value={group} onChange={(event) => setGroup(event.target.value)} className={styles.input}>
              <option value="">all</option>
              {data.groups.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        <label className={styles.control}>
          <span>Minimum weight</span>
          <input
            type="range"
            min={0}
            max={Math.max(0, data.weights.length - 1)}
            step={1}
            value={minIndex}
            onChange={(event) => setMinIndex(Number(event.target.value))}
            aria-valuetext={`${minWeight} references`}
            aria-describedby={`${controlsId}-min`}
            className={styles.range}
            disabled={data.weights.length < 2}
          />
          <output id={`${controlsId}-min`} className={styles.rangeValue}>
            {INT.format(minWeight)}
          </output>
        </label>
        <label className={`${styles.control} ${styles.toggle}`}>
          <input type="checkbox" checked={cyclesOnly} onChange={(event) => setCyclesOnly(event.target.checked)} disabled={data.cycles.length === 0} />
          <span>Cycles only</span>
        </label>
        <button type="button" onClick={fit} className={styles.button}>
          Fit to view
        </button>
        <span className={styles.counts} aria-live="polite">
          {visibility.nodes} of {data.nodes.length} modules, {INT.format(visibility.edges)} of {INT.format(data.edges.length)} edges
        </span>
      </div>

      {data.startWeight > 1 ? (
        <p className={styles.note}>
          This graph has {INT.format(data.edges.length)} edges. The map starts at a minimum weight of {INT.format(data.startWeight)} references, so the picture
          stays readable. Move the slider to the left to see weaker edges.
        </p>
      ) : null}

      <div className={styles.stage}>
        <div className={styles.canvasWrap}>
          <div
            ref={container}
            className={styles.canvas}
            role="img"
            aria-label={`Module graph with ${data.nodes.length} modules and ${data.edges.length} edges. The table below lists the same modules.`}
          />
          {status === "loading" ? <p className={styles.state}>Computing the layout</p> : null}
          {status === "failed" ? <p className={styles.state}>The graph could not be drawn. The table below lists all modules.</p> : null}
          {status === "ready" && needle && matches.length === 0 ? <p className={styles.state}>No module name contains &quot;{query.trim()}&quot;.</p> : null}
          <ul className={styles.legend} aria-label="Legend">
            <li>
              <i className={styles.legendNode} />
              size: lines of code
            </li>
            <li>
              <i className={`${styles.legendNode} ${styles.legendCycle}`} />
              part of a cycle
            </li>
            <li>
              <i className={`${styles.legendBadge} ${styles.red}`}>3</i>
              findings, one of them in the first ten
            </li>
            <li>
              <i className={`${styles.legendBadge} ${styles.warn}`}>1</i>
              findings of lower rank
            </li>
            <li>
              <i className={styles.legendEdge} />
              width: references
            </li>
          </ul>
        </div>

        <aside className={styles.side} aria-label="Details">
          {edge ? (
            <div className={styles.block}>
              <div className={styles.blockHead}>
                <span className={styles.blockTitle}>Edge</span>
                <button type="button" className={styles.close} onClick={() => setEdge(null)}>
                  Close
                </button>
              </div>
              <p className={styles.edgeName}>
                <AppLink href={moduleHref(data.repo, edge.src, data.snapshot || undefined)}>{edge.src}</AppLink>
                <span aria-label="depends on"> → </span>
                <AppLink href={moduleHref(data.repo, edge.dst, data.snapshot || undefined)}>{edge.dst}</AppLink>
              </p>
              {visibility.kept ? <p className={styles.dimText}>The filters would hide this edge. It is shown because it is selected.</p> : null}
              {!shownDetail ? (
                <p className={styles.dimText}>Loading the references</p>
              ) : shownDetail.stale ? (
                <p className={styles.dimText}>The data of this snapshot changed after this page was loaded. Reload the page to see the references of this edge.</p>
              ) : !shownDetail.value ? (
                <p className={styles.dimText}>The graph of this snapshot has no such edge.</p>
              ) : (
                <>
                  <dl className={styles.facts}>
                    <div>
                      <dt>Weight</dt>
                      <dd className="num">{INT.format(shownDetail.value.weight)} references</dd>
                    </div>
                    <div>
                      <dt>Back edge</dt>
                      <dd className="num">{shownDetail.value.reverseWeight > 0 ? `${INT.format(shownDetail.value.reverseWeight)} references` : "none"}</dd>
                    </div>
                    <div>
                      <dt>Cycle</dt>
                      <dd>{shownDetail.value.inCycle ? "part of a cycle" : "no"}</dd>
                    </div>
                  </dl>
                  <span className={styles.blockTitle}>
                    Sample references, {shownDetail.value.samples.length} of {INT.format(shownDetail.value.weight)}
                  </span>
                  {shownDetail.value.samples.length === 0 ? (
                    <p className={styles.dimText}>The export holds no sample for this edge.</p>
                  ) : (
                    <ol className={styles.samples}>
                      {shownDetail.value.samples.map((sample, index) => (
                        <li key={index}>
                          <span className={styles.file} title={sample.srcFile}>
                            {sample.url ? (
                              <a href={sample.url} target="_blank" rel="noreferrer">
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
                          <span className={styles.fileTarget} title={sample.dstFile}>
                            uses {sample.dstFile.split("/").at(-1)}
                            {sample.heuristic ? <em> by heuristic</em> : null}
                          </span>
                        </li>
                      ))}
                    </ol>
                  )}
                  <p className={styles.links}>
                    <NoteLink repo={data.repo} id={shownDetail.value.graphNote}>
                      Graph note
                    </NoteLink>
                    <AppLink href={moduleHref(data.repo, edge.src, data.snapshot || undefined)}>All file edges of {edge.src}</AppLink>
                  </p>
                </>
              )}
            </div>
          ) : panelNode ? (
            <div className={styles.block}>
              <div className={styles.blockHead}>
                <span className={styles.blockTitle}>Module</span>
                {selected ? (
                  <button type="button" className={styles.close} onClick={() => setSelected(null)}>
                    Close
                  </button>
                ) : null}
              </div>
              <p className={styles.edgeName}>{panelNode.id}</p>
              <Facts node={panelNode} />
              <p className={styles.links}>
                <AppLink href={moduleHref(data.repo, panelNode.id, data.snapshot || undefined)}>Open the module</AppLink>
              </p>
            </div>
          ) : (
            <div className={styles.block}>
              <span className={styles.blockTitle}>How to read</span>
              <p className={styles.dimText}>An arrow points from a module to a module it uses. Point at a module to see its neighbours. Click a module to open it. Click an edge to see the lines behind it.</p>
            </div>
          )}

          <div className={styles.block}>
            <span className={styles.blockTitle}>
              Cycles <span className={styles.count}>{data.cycles.length}</span>
            </span>
            {data.cycles.length === 0 ? (
              <p className={styles.dimText}>No cycle between modules.</p>
            ) : (
              <ol className={styles.cycles}>
                {data.cycles.slice(0, 8).map((members, index) => (
                  <li key={index}>
                    <span className={styles.cycleSize}>{members.length} modules</span>
                    <span className={styles.cycleMembers}>
                      {members.slice(0, 12).map((name) => (
                        <AppLink key={name} href={moduleHref(data.repo, name, data.snapshot || undefined)}>
                          {name}
                        </AppLink>
                      ))}
                      {members.length > 12 ? <span className={styles.dimText}>+{members.length - 12}</span> : null}
                    </span>
                    <AppLink href={mapHref(data.repo, { snapshot: data.snapshot || undefined, highlight: members.slice(0, 40) })} className={styles.cycleShow}>
                      Mark in the map
                    </AppLink>
                  </li>
                ))}
                {data.cycles.length > 8 ? <li className={styles.dimText}>{data.cycles.length - 8} more cycles</li> : null}
              </ol>
            )}
          </div>

          {highlight.length > 0 ? (
            <div className={styles.block}>
              <span className={styles.blockTitle}>Marked</span>
              <p className={styles.cycleMembers}>
                {highlight.map((name) =>
                  byId.has(name) ? (
                    <AppLink key={name} href={moduleHref(data.repo, name, data.snapshot || undefined)}>
                      {name}
                    </AppLink>
                  ) : (
                    <span key={name} className={styles.dimText} title="Not a module of this snapshot">
                      {name}
                    </span>
                  ),
                )}
              </p>
            </div>
          ) : null}

          {hidden > 0 ? (
            <p className={styles.dimText}>
              {INT.format(hidden)} {hidden === 1 ? "edge is" : "edges are"} hidden by the filters.
            </p>
          ) : null}
        </aside>
      </div>
    </div>
  );
}
