import { getOrg } from "@/lib/org";
import { currentViewer } from "@/lib/viewer";

// When the rollup of an org was written. An open org page asks for it and reloads its data when it changes.
// The rollup is rewritten only when its content changes, so a stamp change always means new numbers.
export async function GET(_request: Request, context: RouteContext<"/api/org/[org]/stamp">) {
  // The proxy lets no request without a login through; the route checks it again (docs/adr/0228).
  if (!(await currentViewer())) return Response.json({ error: "login required" }, { status: 401 });
  const { org } = await context.params;
  const rollup = await getOrg(org);
  return Response.json({ generated_at: rollup?.generated_at || null });
}
