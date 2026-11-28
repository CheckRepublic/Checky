// What the server sends to the canvas of the module map. Types only.
// The file-level graph and the samples of the edges stay on the server.

export type MapTone = "red" | "warn" | "muted";

export interface MapNode {
  id: string;
  group: string;
  files: number;
  loc: number;
  fanIn: number;
  fanOut: number;
  /** Index of the cycle the module is part of, or -1. */
  cycle: number;
  /** Number of findings that name the module. */
  findings: number;
  /** Tone of the worst finding. null: no finding. */
  tone: MapTone | null;
}

/** [index of the source node, index of the target node, number of file-level references] */
export type MapEdge = [src: number, dst: number, weight: number];

export interface MapData {
  repo: string;
  /** Label of the snapshot, or "" when the manifest names none. */
  snapshot: string;
  /** Id of the code.dependency_graph note. */
  graphNote: string;
  /** Sorted by group, then by name. */
  nodes: MapNode[];
  /** Sorted by source, then by target. */
  edges: MapEdge[];
  /** Non-empty group names, sorted. */
  groups: string[];
  /** Draw a box around each group. False when many edges cross the groups: boxes would then stretch the picture. */
  boxed: boolean;
  /** Members of each cycle. */
  cycles: string[][];
  /** The distinct edge weights, ascending. The slider steps through them. */
  weights: number[];
  /** Minimum weight the map starts with. Above 1 only for large graphs. */
  startWeight: number;
}

/** State of the controls, as read from the search params of the page. */
export interface MapInitial {
  select?: string;
  /** "src->dst" */
  edge?: string;
  cycles?: boolean;
  min?: number;
  group?: string;
  q?: string;
}

export interface EdgeSampleDetail {
  srcFile: string;
  dstFile: string;
  line: number | null;
  /** True: found by a heuristic. False: resolved through an import. null: the export does not say. */
  heuristic: boolean | null;
  /** Link to the line on GitHub. null without a GitHub repo or commit. */
  url: string | null;
}

/** Answer of /api/<repo>/edge. */
export interface EdgeDetail {
  src: string;
  dst: string;
  weight: number;
  inCycle: boolean;
  /** Weight of the edge in the other direction, 0 when there is none. */
  reverseWeight: number;
  samples: EdgeSampleDetail[];
  graphNote: string;
}
