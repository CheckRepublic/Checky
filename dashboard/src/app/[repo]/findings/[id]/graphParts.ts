import type { Finding } from "@/lib/findings";
import { parseSelector, type ModuleGraph } from "@/lib/graph";

export interface NamedEdge {
  selector: string;
  src: string;
  dst: string;
}

export interface GraphParts {
  /** Selectors of the finding that are module edges of the graph. */
  edges: NamedEdge[];
  /** Selectors that are no module edge of this graph. */
  other: string[];
  /** The modules of the finding and the ends of its edges. */
  involved: string[];
}

export function graphParts(finding: Finding, graph: ModuleGraph | null): GraphParts {
  const edges: NamedEdge[] = [];
  const other: string[] = [];
  for (const selector of finding.selectors) {
    const edge = parseSelector(selector);
    if (edge && graph?.byName.has(edge.src) && graph.byName.has(edge.dst)) edges.push({ selector, ...edge });
    else other.push(selector);
  }
  const involved = [...new Set([...finding.modules, ...edges.flatMap((edge) => [edge.src, edge.dst])])];
  return { edges, other, involved };
}
