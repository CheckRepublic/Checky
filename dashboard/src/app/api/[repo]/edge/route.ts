import type { NextRequest } from "next/server";

import { edgeDetail } from "@/components/views/mapData";
import { getManifest } from "@/lib/board";
import { getModuleGraph } from "@/lib/graph";
import { currentViewer } from "@/lib/viewer";

/** The form of a note id: the board writes "n_" and the first 16 hex characters of the content hash. */
const NOTE_ID = /^n_[0-9a-f]{16}$/;

// One edge of the module map with its sample references.
// The map asks for it when an edge is clicked, so the page does not carry the samples of all edges.
// The map names the graph note it was drawn from. The answer comes from that note or not at all,
// so a map that was open during a new export never shows the lines of another graph.
export async function GET(request: NextRequest, context: RouteContext<"/api/[repo]/edge">) {
  // The proxy lets no request without a login through; the route checks it again (docs/adr/0228).
  if (!(await currentViewer())) return Response.json({ error: "login required" }, { status: 401 });
  const { repo } = await context.params;
  const params = request.nextUrl.searchParams;
  const src = params.get("src") ?? "";
  const dst = params.get("dst") ?? "";
  const graphNote = params.get("graph") ?? "";
  if (src.length === 0 || dst.length === 0) return Response.json({ error: "src and dst are required" }, { status: 400 });
  // A text that is no note id is a wrong request (400). Only a well-formed id of another note means a stale map (409).
  if (!NOTE_ID.test(graphNote)) return Response.json({ error: "graph must be the id of the graph note: n_ and 16 hex characters" }, { status: 400 });

  const [manifest, graph] = await Promise.all([getManifest(repo), getModuleGraph(repo, params.get("snapshot"))]);
  if (graph?.note.id !== graphNote) return Response.json({ error: "this note is not the graph of the snapshot, reload the map" }, { status: 409 });
  const detail = edgeDetail(graph, manifest?.github, src, dst);
  if (!detail) return Response.json({ error: "no such edge" }, { status: 404 });
  return Response.json(detail);
}
