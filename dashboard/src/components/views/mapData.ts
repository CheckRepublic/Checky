import "server-only";

import { findingsPerModule, getFindings, type ModuleFindings } from "@/lib/findings";
import { edgeKey, fileUrl, type ModuleGraph } from "@/lib/graph";
import type { Snapshot } from "@/lib/types";

import type { EdgeDetail, MapData } from "./mapTypes";

/** The part of the module graph the map draws: nodes, edges as index triples, cycles. */
export function toMapData(repo: string, graph: ModuleGraph, perModule: Map<string, ModuleFindings>): MapData {
  const position = new Map(graph.modules.map((module, index) => [module.name, index]));
  const weights = graph.edges.map((edge) => edge.weight);
  const groups = [...new Set(graph.modules.map((module) => module.group).filter((group) => group.length > 0))].sort((a, b) => a.localeCompare(b));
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
    cycles: graph.cycles,
    weights: [...new Set(weights)].sort((a, b) => a - b),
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
