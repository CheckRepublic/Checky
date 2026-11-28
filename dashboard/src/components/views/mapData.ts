import "server-only";

import { findingsPerModule, getFindings, type ModuleFindings } from "@/lib/findings";
import { edgeKey, fileUrl, type ModuleGraph } from "@/lib/graph";
import type { Snapshot } from "@/lib/types";

import type { EdgeDetail, MapData } from "./mapTypes";

/**
 * Number of edges a map draws at the start: two per module, and at least 60.
 * A graph with more edges starts with a minimum weight, so the picture stays readable.
 */
export function edgeBudget(modules: number): number {
  return Math.max(60, modules * 2);
}

/** Groups get a box when there are few of them and at most this share of the edges runs between groups. */
const MAX_BOXES = 6;
const MAX_CROSSING_SHARE = 0.1;

/** The smallest weight that keeps at most `budget` edges. 1 when all edges fit. */
export function startWeightFor(weights: readonly number[], budget: number): number {
  if (weights.length <= budget) return 1;
  const sorted = [...weights].sort((a, b) => b - a);
  const cut = sorted[budget - 1] ?? 1;
  // Edges of the weight at the cut are kept or dropped together, so the result does not depend on their order.
  const kept = sorted.filter((weight) => weight >= cut).length;
  return kept <= budget ? cut : cut + 1;
}

/** The part of the module graph the canvas draws: nodes, edges as index triples, cycles. */
export function toMapData(repo: string, graph: ModuleGraph, perModule: Map<string, ModuleFindings>): MapData {
  const position = new Map(graph.modules.map((module, index) => [module.name, index]));
  const weights = graph.edges.map((edge) => edge.weight);
  const groups = [...new Set(graph.modules.map((module) => module.group).filter((group) => group.length > 0))].sort((a, b) => a.localeCompare(b));
  const crossing = graph.edges.filter((edge) => graph.byName.get(edge.src)!.group !== graph.byName.get(edge.dst)!.group).length;
  return {
    repo,
    snapshot: graph.snapshot?.label ?? "",
    graphNote: graph.note.id,
    nodes: graph.modules.map((module) => {
      const findings = perModule.get(module.name);
      return {
        id: module.name,
        group: module.group,
        files: module.files,
        loc: module.loc,
        fanIn: module.fanIn,
        fanOut: module.fanOut,
        cycle: module.cycle,
        findings: findings?.count ?? 0,
        tone: findings?.tone ?? null,
      };
    }),
    edges: graph.edges.map((edge) => [position.get(edge.src)!, position.get(edge.dst)!, edge.weight]),
    groups,
    boxed: groups.length > 0 && groups.length <= MAX_BOXES && crossing <= graph.edges.length * MAX_CROSSING_SHARE,
    cycles: graph.cycles,
    weights: [...new Set(weights)].sort((a, b) => a - b),
    startWeight: startWeightFor(weights, edgeBudget(graph.modules.length)),
  };
}

export async function moduleFindings(repo: string, snapshot: Snapshot | null): Promise<Map<string, ModuleFindings>> {
  return findingsPerModule(await getFindings(repo, snapshot));
}

/** One module edge with its sample references and their links to GitHub. */
export function edgeDetail(graph: ModuleGraph, github: string | undefined, src: string, dst: string): EdgeDetail | null {
  const edge = graph.edgeByKey.get(edgeKey(src, dst));
  if (!edge) return null;
  return {
    src,
    dst,
    weight: edge.weight,
    inCycle: edge.inCycle,
    reverseWeight: graph.edgeByKey.get(edgeKey(dst, src))?.weight ?? 0,
    samples: edge.samples.slice(0, 5).map((sample) => ({
      srcFile: sample.src_file,
      dstFile: sample.dst_file,
      line: sample.line,
      heuristic: sample.heuristic,
      url: fileUrl(github, graph.commit, sample.src_file, sample.line),
    })),
    graphNote: graph.note.id,
  };
}
