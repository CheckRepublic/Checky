import type { ELK as ElkInstance, ElkNode, LayoutOptions } from "elkjs/lib/elk-api";

// ELK lays out both canvases. The bundled build runs the layout on the main thread without a
// worker file, which is what Turbopack can serve; it is loaded on demand so the server bundle and
// pages without a canvas never pay for it.

let instance: Promise<ElkInstance> | null = null;

function elk(): Promise<ElkInstance> {
  instance ??= import("elkjs/lib/elk.bundled.js").then(({ default: ELK }) => new ELK());
  return instance;
}

export interface LayoutBox {
  id: string;
  width: number;
  height: number;
  /** Id of the group the box sits in. */
  parent?: string;
}

export interface LayoutGroup {
  id: string;
  /** Room at the top for the label chip. */
  labelHeight: number;
}

export interface LayoutResult {
  /** Top-left corner. Relative to the group for a box in a group, as React Flow wants for a child node. */
  positions: Map<string, { x: number; y: number }>;
  groups: Map<string, { x: number; y: number; width: number; height: number }>;
  /** Size of the whole drawing, for a canvas that takes the shape of its graph. */
  width: number;
  height: number;
  /**
   * ELK's route of every edge between top-level boxes: start, bends, end. A canvas that draws its edges
   * along these keeps them out from under the cards; one that draws its own curves can ignore them.
   */
  routes: Map<string, { x: number; y: number }[]>;
}

/** Layout options are strings in ELK's JSON format; numbers are converted here so callers can write them plainly. */
export function elkOptions(options: Record<string, string | number | boolean>): LayoutOptions {
  return Object.fromEntries(Object.entries(options).map(([key, value]) => [key, String(value)]));
}

/**
 * Lays out boxes, optional groups around them, and the edges between them with ELK.
 * The same input gives the same picture: the options fix the random seed and the model order.
 */
export async function layoutGraph(input: {
  boxes: readonly LayoutBox[];
  groups?: readonly LayoutGroup[];
  edges: readonly { id: string; source: string; target: string }[];
  options: LayoutOptions;
  /** Options for each group. ELK reads the options of a nested graph from its parent node. */
  groupOptions?: LayoutOptions;
}): Promise<LayoutResult> {
  const groups = input.groups ?? [];
  const groupIds = new Set(groups.map((group) => group.id));
  const toElk = (box: LayoutBox): ElkNode => ({ id: box.id, width: box.width, height: box.height });
  const children: ElkNode[] = [
    ...groups.map((group) => ({
      id: group.id,
      layoutOptions: { ...input.groupOptions, "elk.padding": `[top=${group.labelHeight},left=16,bottom=16,right=16]` },
      children: input.boxes.filter((box) => box.parent === group.id).map(toElk),
    })),
    ...input.boxes.filter((box) => !box.parent || !groupIds.has(box.parent)).map(toElk),
  ];
  const graph: ElkNode = {
    id: "root",
    layoutOptions: input.options,
    children,
    edges: input.edges.map((edge) => ({ id: edge.id, sources: [edge.source], targets: [edge.target] })),
  };

  const result = await (await elk()).layout(graph);
  const positions = new Map<string, { x: number; y: number }>();
  const boxes = new Map<string, { x: number; y: number; width: number; height: number }>();
  for (const child of result.children ?? []) {
    if (groupIds.has(child.id)) {
      boxes.set(child.id, { x: child.x ?? 0, y: child.y ?? 0, width: child.width ?? 0, height: child.height ?? 0 });
      for (const inner of child.children ?? []) positions.set(inner.id, { x: inner.x ?? 0, y: inner.y ?? 0 });
    } else {
      positions.set(child.id, { x: child.x ?? 0, y: child.y ?? 0 });
    }
  }
  const routes = new Map<string, { x: number; y: number }[]>();
  for (const edge of result.edges ?? []) {
    const section = edge.sections?.[0];
    if (section) routes.set(edge.id, [section.startPoint, ...(section.bendPoints ?? []), section.endPoint].map((point) => ({ x: point.x, y: point.y })));
  }
  return { positions, groups: boxes, width: result.width ?? 0, height: result.height ?? 0, routes };
}
