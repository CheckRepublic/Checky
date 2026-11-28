"use client";

import type { Core, ElementDefinition, LayoutOptions, StylesheetJson } from "cytoscape";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import { Chip, type ChipTone } from "@/components/Chip";
import { DirectionMark, Magnitude, VerdictChip } from "@/components/DriftMarks";
import { NoteLink } from "@/components/NoteLink";
import type { DiffEdge, DiffGraphModel, DiffNode, EdgeStatus } from "@/lib/diffGraph";

import styles from "./DiffGraph.module.css";

interface Props {
  repo: string;
  model: DiffGraphModel;
  scopeParam?: string;
}

type Selection = { kind: "edge" | "node"; id: string } | null;

const STATUS_LABEL: Record<EdgeStatus, string> = { added: "new", removed: "removed", changed: "weight changed", retargeted: "other imports", same: "unchanged" };
const STATUS_TONE: Record<EdgeStatus, ChipTone> = { added: "bonus", removed: "neutral", changed: "det", retargeted: "det", same: "neutral" };
const LIST_LIMIT = 40;

let elkRegistered = false;

/** Shows the whole graph. A graph of a few modules is not blown up to fill the canvas. */
function fitGraph(cy: Core): void {
  cy.fit(undefined, 28);
  if (cy.zoom() > 1.15) {
    cy.zoom(1.15);
    cy.center();
  }
}

interface Tokens {
  panel: string;
  surface: string;
  line: string;
  fg: string;
  muted: string;
  faint: string;
  det: string;
  bonus: string;
  out: string;
  core: string;
  mono: string;
}

/** The colours of the page as the canvas needs them. Read again when the colour scheme changes. */
function readTokens(): Tokens {
  const style = getComputedStyle(document.documentElement);
  const value = (name: string, fallback: string) => style.getPropertyValue(name).trim() || fallback;
  return {
    panel: value("--panel", "#ffffff"),
    surface: value("--panel-2", "#f6f8fb"),
    line: value("--line", "#cbd5e1"),
    fg: value("--fg", "#0f172a"),
    muted: value("--muted", "#475569"),
    faint: value("--faint", "#64748b"),
    det: value("--det", "#0369a1"),
    bonus: value("--bonus", "#6d28d9"),
    out: value("--out", "#be123c"),
    core: value("--core", "#047857"),
    mono: value("--font-plex-mono", "ui-monospace, monospace"),
  };
}

function stylesheet(t: Tokens): StylesheetJson {
  return [
    {
      selector: "node",
      style: {
        shape: "round-rectangle",
        width: "data(width)",
        height: 32,
        "background-color": t.panel,
        "border-width": 1,
        "border-color": t.line,
        label: "data(label)",
        "font-family": t.mono,
        "font-size": 13,
        color: t.fg,
        "text-valign": "center",
        "text-halign": "center",
      },
    },
    { selector: "node.added", style: { "border-color": t.bonus, "border-width": 2 } },
    { selector: "node.removed", style: { "border-style": "dashed", "border-color": t.faint, "background-color": t.surface, color: t.faint } },
    { selector: "node.cycleRemoved", style: { "border-color": t.core, "border-width": 2 } },
    { selector: "node.cycleAdded", style: { "border-color": t.out, "border-width": 2.5 } },
    {
      selector: "edge",
      style: {
        "curve-style": "bezier",
        width: "data(width)",
        "line-color": t.line,
        "target-arrow-color": t.line,
        "target-arrow-shape": "triangle",
        "arrow-scale": 0.9,
      },
    },
    { selector: "edge.added", style: { "line-color": t.bonus, "target-arrow-color": t.bonus, "z-index": 3 } },
    {
      selector: "edge.removed",
      style: { "line-color": t.muted, "target-arrow-color": t.muted, "line-style": "dashed", "line-dash-pattern": [2, 5], "target-arrow-fill": "hollow", "z-index": 2 },
    },
    { selector: "edge.changed", style: { "line-color": t.det, "target-arrow-color": t.det, "z-index": 2 } },
    {
      selector: "edge.retargeted",
      style: { "line-color": t.det, "target-arrow-color": t.det, "line-style": "dashed", "line-dash-pattern": [7, 4], "z-index": 2 },
    },
    { selector: "edge.cycle", style: { "underlay-color": t.out, "underlay-opacity": 0.24, "underlay-padding": 4 } },
    {
      selector: "edge[label]",
      style: {
        label: "data(label)",
        "font-family": t.mono,
        "font-size": 10,
        color: t.muted,
        "text-background-color": t.surface,
        "text-background-opacity": 1,
        "text-background-padding": "2px",
        "text-margin-y": -8,
      },
    },
    { selector: ":selected", style: { "overlay-color": t.det, "overlay-opacity": 0.16, "overlay-padding": 6 } },
  ];
}

function edgeLabel(edge: DiffEdge): string | undefined {
  if (edge.status === "added") return `+${edge.after ?? ""}`;
  if (edge.status === "removed") return `-${edge.before ?? ""}`;
  if (edge.status === "changed") return `${edge.before ?? "?"} > ${edge.after ?? "?"}`;
  if (edge.status === "retargeted" && edge.imports) return `+${edge.imports.added} -${edge.imports.removed}`;
  return undefined;
}

function elements(model: DiffGraphModel): ElementDefinition[] {
  const nodes: ElementDefinition[] = model.nodes.map((node) => ({
    group: "nodes",
    data: { id: node.id, label: node.id, width: Math.max(60, node.id.length * 8.3 + 24) },
    classes: [node.status === "same" ? "" : node.status, node.cycle === "added" ? "cycleAdded" : node.cycle === "removed" ? "cycleRemoved" : ""].filter(Boolean).join(" "),
  }));
  const edges: ElementDefinition[] = model.edges.map((edge) => {
    const weight = edge.after ?? edge.before ?? 1;
    const label = edgeLabel(edge);
    return {
      group: "edges",
      data: { id: edge.id, source: edge.source, target: edge.target, width: 1 + Math.min(3, Math.log10(weight + 1) * 1.3), ...(label ? { label } : {}) },
      classes: [edge.status === "same" ? "" : edge.status, edge.inNewCycle ? "cycle" : ""].filter(Boolean).join(" "),
    };
  });
  return [...nodes, ...edges];
}

const ELK_LAYOUT = {
  name: "elk",
  fit: true,
  padding: 28,
  animate: false,
  nodeDimensionsIncludeLabels: false,
  // ELK routes the edges too, so parallel edges run apart and no edge crosses a module box.
  useElkEdgeGeometry: true,
  elkEdgeRadius: 6,
  elk: {
    algorithm: "layered",
    "elk.direction": "RIGHT",
    "elk.edgeRouting": "ORTHOGONAL",
    "elk.randomSeed": 1,
    "elk.spacing.nodeNode": 22,
    "elk.spacing.edgeNode": 12,
    "elk.spacing.edgeEdge": 8,
    "elk.layered.spacing.nodeNodeBetweenLayers": 70,
    "elk.layered.spacing.edgeNodeBetweenLayers": 14,
    "elk.layered.spacing.edgeEdgeBetweenLayers": 8,
    "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES",
  },
} as unknown as LayoutOptions;

function ItemDetail({ repo, model, id }: { repo: string; model: DiffGraphModel; id: string }) {
  const item = model.items[id];
  if (!item) {
    return (
      <li className={styles.item}>
        <NoteLink repo={repo} id={id} />
      </li>
    );
  }
  return (
    <li className={styles.item}>
      <NoteLink repo={repo} id={item.id} className={styles.itemTitle}>
        {item.title}
      </NoteLink>
      <span className={styles.itemFacts}>
        <DirectionMark direction={item.direction} />
        <Magnitude value={item.magnitude} />
      </span>
      {item.verdict ? (
        <span className={styles.itemFacts}>
          <NoteLink repo={repo} id={item.verdict.id} title="Open the verdict with its basis">
            <VerdictChip value={item.verdict.value} label={item.verdict.label} />
          </NoteLink>
          {item.verdict.againstDerivedAdr ? <span className={styles.hint}>against a derived decision: a signal, not a violation</span> : null}
        </span>
      ) : (
        <span className={styles.hint}>no verdict of the decision model</span>
      )}
      {item.changes.length > 0 ? (
        <span className={styles.itemFacts}>
          <span className={styles.hint} title="Changes merged between the two snapshots in these modules">
            linked changes
          </span>
          {item.changes.map((change) => (
            <NoteLink key={change.id} repo={repo} id={change.id} className={styles.change} title={change.title}>
              {change.label}
            </NoteLink>
          ))}
        </span>
      ) : null}
      {item.code.length > 0 ? (
        <span className={styles.itemFacts}>
          <span className={styles.hint}>code</span>
          {item.code.map((place) =>
            place.url ? (
              <a key={place.label} href={place.url} target="_blank" rel="noreferrer" className={styles.change}>
                {place.label}
              </a>
            ) : (
              <span key={place.label} className="mono">
                {place.label}
              </span>
            ),
          )}
        </span>
      ) : null}
    </li>
  );
}

/** Draws the diff graph with Cytoscape.js and the ELK layered layout. The layout is fixed: nodes cannot be dragged. */
export function DiffGraphCanvas({ repo, model, scopeParam }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const graph = useRef<Core | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  const [selection, setSelection] = useState<Selection>(null);
  const pathname = usePathname();
  const params = useSearchParams();

  const changed = useMemo(
    () => model.edges.filter((edge) => edge.status !== "same").sort((a, b) => b.size - a.size || a.id.localeCompare(b.id)),
    [model],
  );

  useEffect(() => {
    let cancelled = false;
    let cy: Core | null = null;
    const scheme = window.matchMedia("(prefers-color-scheme: dark)");
    const restyle = () => cy?.style(stylesheet(readTokens()));

    (async () => {
      if (model.nodes.length === 0) return;
      const [{ default: cytoscape }, { default: elk }] = await Promise.all([import("cytoscape"), import("cytoscape-elk")]);
      if (cancelled || !container.current) return;
      if (!elkRegistered) {
        cytoscape.use(elk);
        elkRegistered = true;
      }
      cy = cytoscape({
        container: container.current,
        elements: elements(model),
        style: stylesheet(readTokens()),
        layout: { name: "preset" },
        minZoom: 0.15,
        maxZoom: 3,
        userZoomingEnabled: false,
        boxSelectionEnabled: false,
        autoungrabify: true,
        selectionType: "single",
      });
      graph.current = cy;
      cy.on("tap", "edge", (event) => setSelection({ kind: "edge", id: event.target.id() }));
      cy.on("tap", "node", (event) => setSelection({ kind: "node", id: event.target.id() }));
      cy.on("tap", (event) => {
        if (event.target === cy) setSelection(null);
      });
      const layout = cy.layout(ELK_LAYOUT);
      layout.one("layoutstop", () => {
        if (cancelled) return;
        if (cy) fitGraph(cy);
        setState("ready");
      });
      layout.run();
      scheme.addEventListener("change", restyle);
    })().catch(() => {
      if (!cancelled) setState("failed");
    });

    return () => {
      cancelled = true;
      scheme.removeEventListener("change", restyle);
      cy?.destroy();
      graph.current = null;
    };
  }, [model]);

  useEffect(() => {
    const cy = graph.current;
    if (!cy || state !== "ready") return;
    cy.elements().unselect();
    if (selection) cy.getElementById(selection.id).select();
  }, [selection, state]);

  const zoom = (factor: number) => {
    const cy = graph.current;
    if (!cy) return;
    cy.zoom({ level: cy.zoom() * factor, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
  };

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

  return (
    <div className={styles.frame}>
      <div className={`${styles.stage} ${model.nodes.length <= 8 ? styles.small : ""}`}>
        <div ref={container} className={styles.canvas} role="img" aria-label={`Module graph of ${model.pair.toLabel} with the changes since ${model.pair.fromLabel}`} />
        {empty ? (
          <p className={styles.nothing}>
            No module edge differs between {model.pair.fromLabel} and {model.pair.toLabel}: {totals.modules} modules and {totals.same} module edges are the same at both snapshots. {showAll}
          </p>
        ) : state === "loading" ? (
          <p className={styles.state}>Laying out {model.nodes.length} modules</p>
        ) : null}
        {state === "failed" ? <p className={styles.state}>The graph could not be drawn in this browser. The tables below hold the same changes.</p> : null}
        <div className={styles.controls}>
          <button type="button" onClick={() => zoom(1.25)} aria-label="Zoom in" title="Zoom in">
            +
          </button>
          <button type="button" onClick={() => zoom(0.8)} aria-label="Zoom out" title="Zoom out">
            -
          </button>
          <button type="button" onClick={() => graph.current && fitGraph(graph.current)} title="Show the whole graph">
            Fit
          </button>
        </div>
      </div>

      <aside className={`${styles.side} ${model.nodes.length <= 8 ? styles.small : ""}`} aria-live="polite">
        {edge ? (
          <>
            <div className={styles.sideHead}>
              <h3 className={styles.sideTitle}>
                <span className="mono">{edge.source}</span>
                <span className={styles.arrow} aria-hidden="true" />
                <span className="mono">{edge.target}</span>
              </h3>
              <button type="button" className={styles.back} onClick={() => setSelection(null)}>
                All changed edges
              </button>
            </div>
            <div className={styles.facts}>
              <Chip tone={STATUS_TONE[edge.status]}>{STATUS_LABEL[edge.status]}</Chip>
              {edge.inNewCycle ? <Chip tone="out">part of a new cycle</Chip> : null}
              <span className={styles.weights}>
                {edge.before ?? 0} references at {model.pair.fromLabel}, {edge.after ?? 0} at {model.pair.toLabel}
              </span>
            </div>
            {edge.items.length > 0 ? (
              <ul className={styles.items}>
                {edge.items.map((id) => (
                  <ItemDetail key={id} repo={repo} model={model} id={id} />
                ))}
              </ul>
            ) : (
              <p className={styles.hint}>{edge.status === "same" ? "This edge did not change, so no drift item is about it." : "The export holds no drift item for this edge."}</p>
            )}
          </>
        ) : node ? (
          <>
            <div className={styles.sideHead}>
              <h3 className={styles.sideTitle}>
                <span className="mono">{node.id}</span>
              </h3>
              <button type="button" className={styles.back} onClick={() => setSelection(null)}>
                All changed edges
              </button>
            </div>
            <div className={styles.facts}>
              {node.status === "added" ? <Chip tone="bonus">new module</Chip> : node.status === "removed" ? <Chip>removed module</Chip> : <Chip>module in both snapshots</Chip>}
              {node.cycle === "added" ? <Chip tone="out">in a new cycle</Chip> : node.cycle === "removed" ? <Chip tone="core">left a cycle</Chip> : null}
              {node.files !== null ? <span className={styles.weights}>{node.files.toLocaleString("en-US")} files</span> : null}
            </div>
            {node.items.length > 0 ? (
              <ul className={styles.items}>
                {node.items.map((id) => (
                  <ItemDetail key={id} repo={repo} model={model} id={id} />
                ))}
              </ul>
            ) : null}
            <ul className={styles.list}>
              {model.edges
                .filter((entry) => entry.source === node.id || entry.target === node.id)
                .filter((entry) => entry.status !== "same")
                .map((entry) => (
                  <li key={entry.id}>
                    <button type="button" className={styles.pick} onClick={() => setSelection({ kind: "edge", id: entry.id })}>
                      <span className="mono">{entry.id.replace("->", " to ")}</span>
                      <Chip tone={STATUS_TONE[entry.status]}>{STATUS_LABEL[entry.status]}</Chip>
                    </button>
                  </li>
                ))}
            </ul>
          </>
        ) : (
          <>
            <div className={styles.sideHead}>
              <h3 className={styles.sideTitle}>Changed edges</h3>
              <span className={styles.count}>{drawn.changedTotal}</span>
            </div>
            {changed.length > 0 ? <p className={styles.hint}>Largest change first. Select one to see its drift item.</p> : null}
            {changed.length === 0 ? (
              <p className={styles.hint}>No module edge changed between {model.pair.fromLabel} and {model.pair.toLabel}.</p>
            ) : (
              <ul className={styles.list}>
                {changed.slice(0, LIST_LIMIT).map((entry) => (
                  <li key={entry.id}>
                    <button type="button" className={styles.pick} data-edge={entry.id} onClick={() => setSelection({ kind: "edge", id: entry.id })}>
                      <span className="mono">{entry.id.replace("->", " to ")}</span>
                      <span className={styles.pickChips}>
                        {entry.inNewCycle ? <Chip tone="out">cycle</Chip> : null}
                        <Chip tone={STATUS_TONE[entry.status]}>{STATUS_LABEL[entry.status]}</Chip>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {drawn.changedTotal > Math.min(changed.length, LIST_LIMIT) ? (
              <p className={styles.hint}>{drawn.changedTotal - Math.min(changed.length, LIST_LIMIT)} more are in the tables below.</p>
            ) : null}
          </>
        )}
      </aside>

      <div className={styles.legend}>
        <span className={styles.key}>
          <i className={styles.same} />
          unchanged {totals.same}
        </span>
        <span className={styles.key}>
          <i className={styles.added} />
          new {totals.added}
        </span>
        <span className={styles.key}>
          <i className={styles.removed} />
          removed {totals.removed}
        </span>
        <span className={styles.key}>
          <i className={styles.changed} />
          weight changed {totals.changed}
        </span>
        <span className={styles.key}>
          <i className={styles.retargeted} />
          same edge, other imports {totals.retargeted}
        </span>
        <span className={styles.key}>
          <i className={styles.cycle} />
          in a new cycle
        </span>
        <span className={styles.key}>
          <b className={styles.nodeAdded} />
          new module
        </span>
        <span className={styles.key}>
          <b className={styles.nodeRemoved} />
          removed module
        </span>
        <span className={styles.key}>
          <b className={styles.nodeCycleAdded} />
          module in a new cycle
        </span>
        <span className={styles.key}>
          <b className={styles.nodeCycleRemoved} />
          module that left a cycle
        </span>
        <span className={styles.scope}>
          {drawn.changed < drawn.changedTotal ? (
            <span>
              The {drawn.changed} largest of {drawn.changedTotal} changed edges are drawn, with their {model.nodes.length} modules.
            </span>
          ) : !empty && (hidden.modules > 0 || hidden.edges > 0) ? (
            <span>
              {hidden.modules} modules and {hidden.edges} edges without a change are not drawn.
            </span>
          ) : null}
          {empty ? null : showAll}
          {scopeParam && model.scope === "all" && drawn.changedTotal > 0 && totals.same > 0 ? (
            <Link href={scopeHref("changes")} scroll={false}>Show changed part only</Link>
          ) : null}
          {!model.canShowAll || model.truncated ? <span>The whole graph is too large to draw.</span> : null}
        </span>
      </div>
    </div>
  );
}
