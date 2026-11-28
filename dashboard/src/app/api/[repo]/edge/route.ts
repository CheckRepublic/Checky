import type { NextRequest } from "next/server";

import { edgeDetail } from "@/components/views/mapData";
import { getManifest } from "@/lib/board";
import { getModuleGraph } from "@/lib/graph";

// One edge of the module map with its sample references.
// The map asks for it when an edge is clicked, so the page does not carry the samples of all edges.
export async function GET(request: NextRequest, context: RouteContext<"/api/[repo]/edge">) {
  const { repo } = await context.params;
  const params = request.nextUrl.searchParams;
  const src = params.get("src") ?? "";
  const dst = params.get("dst") ?? "";
  if (src.length === 0 || dst.length === 0) return Response.json({ error: "src and dst are required" }, { status: 400 });

  const [manifest, graph] = await Promise.all([getManifest(repo), getModuleGraph(repo, params.get("snapshot"))]);
  const detail = graph ? edgeDetail(graph, manifest?.github, src, dst) : null;
  if (!detail) return Response.json({ error: "no such edge" }, { status: 404 });
  return Response.json(detail);
}
