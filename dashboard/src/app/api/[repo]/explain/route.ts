import { explainFor } from "@/lib/explain";
import { currentViewer } from "@/lib/viewer";

// The line Checky says at a box (docs/adr/0305), for lib/checkyExplainClient.ts. A route and not only a
// server action: the browser runs server actions one at a time, so prefetches of the next stops would
// wait behind each other and in front of the chat. Fetches run side by side.

export async function POST(request: Request, context: RouteContext<"/api/[repo]/explain">) {
  const viewer = await currentViewer();
  if (!viewer) return Response.json({ ok: false }, { status: 401 });
  const { repo } = await context.params;
  let body: unknown = null;
  try {
    body = await request.json();
  } catch {
    return Response.json({ ok: false }, { status: 400 });
  }
  const result = await explainFor(viewer, repo, body);
  return Response.json(result, { headers: { "cache-control": "no-store" } });
}
