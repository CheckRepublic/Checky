import { getManifest } from "@/lib/board";
import { currentViewer } from "@/lib/viewer";

// When the export of a repo was written. An open page asks for it and reloads its data when it changes.
export async function GET(_request: Request, context: RouteContext<"/api/[repo]/stamp">) {
  // The proxy lets no request without a login through; the route checks it again (docs/adr/0228).
  if (!(await currentViewer())) return Response.json({ error: "login required" }, { status: 401 });
  const { repo } = await context.params;
  const manifest = await getManifest(repo);
  return Response.json({ generated_at: manifest?.generated_at ?? null });
}
