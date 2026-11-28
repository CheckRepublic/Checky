// The model of the diff graph as the server hands it to the browser.
// Types only, so the client component can import this file.

export type DiffScope = "all" | "changes";

/** "retargeted": the edge stayed with about the same weight, but other imports stand behind it. */
export type EdgeStatus = "same" | "added" | "removed" | "changed" | "retargeted";

export interface DiffNode {
  /** Module name. */
  id: string;
  group: string;
  files: number | null;
  status: "same" | "added" | "removed";
  /** The module is part of a cycle that appeared or disappeared. */
  cycle: "added" | "removed" | null;
  /** Ids of the drift items about this module (cycles). */
  items: string[];
}

export interface DiffEdge {
  /** "src->dst", the selector used in drift items and findings. */
  id: string;
  source: string;
  target: string;
  status: EdgeStatus;
  /** References at the earlier and at the later snapshot. */
  before: number | null;
  after: number | null;
  inNewCycle: boolean;
  /** References that changed: all of a new or removed edge, the difference of a changed one, the imports added and removed of a retargeted one. */
  size: number;
  /** Imports added and removed behind a retargeted edge. */
  imports: { added: number; removed: number } | null;
  /** Ids of the drift items about this edge. */
  items: string[];
}

export interface DiffItemInfo {
  id: string;
  type: string;
  title: string;
  direction: "worse" | "better" | "neutral";
  magnitude: number;
  verdict: { id: string; value: string; label: string; againstDerivedAdr: boolean } | null;
  /** Changes merged between the two snapshots in the modules of the item: the basis of the verdict. */
  changes: { id: string; label: string; title: string }[];
  /** The first lines of code of the item, with a link to GitHub. */
  code: { label: string; url: string | null }[];
}

export interface DiffGraphModel {
  pair: { label: string; fromLabel: string; toLabel: string };
  nodes: DiffNode[];
  edges: DiffEdge[];
  items: Record<string, DiffItemInfo>;
  /** Counts over the whole graph, also the part that is not drawn. */
  totals: { added: number; removed: number; changed: number; retargeted: number; same: number; modules: number };
  hidden: { modules: number; edges: number };
  /** Changed edges in the picture and in the whole graph. They differ when only the largest changes are drawn. */
  drawn: { changed: number; changedTotal: number };
  scope: DiffScope;
  /** False when the whole graph is too large to draw. */
  canShowAll: boolean;
  /** True when the graph was too large and edges or modules were left out. */
  truncated: boolean;
  /** What the picture rests on: both graphs, the later graph plus drift items, or drift items alone. */
  basis: "graphs" | "later_graph" | "items";
  graphNotes: { before: string | null; after: string | null };
}
