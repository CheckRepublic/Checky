"use server";

import { explainFor, type ExplainInput, type ExplainResult } from "@/lib/explain";
import { currentViewer } from "@/lib/viewer";

// The line Checky says at a box, as a server action (docs/adr/0305). The browser uses the route
// /api/[repo]/explain through lib/checkyExplainClient.ts instead: server actions run one after the other
// in the browser, so a prefetch would hold up the chat and the next stop. Both share lib/explain.ts.

/** One or two sentences about a box: what it means for this reader. { ok: false } when there is none. */
export async function explainBox(repo: string, box: ExplainInput): Promise<ExplainResult> {
  return explainFor(await currentViewer(), repo, box);
}
