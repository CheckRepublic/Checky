import { readFile } from "node:fs/promises";
import path from "node:path";

import { resultsDir, safe } from "@/lib/board";
import { currentViewer } from "@/lib/viewer";

export const dynamic = "force-dynamic";

const LOOK_EVERY_MS = 500;
const BEAT_EVERY_MS = 15_000;

// What a round does right now, as server-sent events. The runner is another process and writes the status
// file of the repo beside the export. This route sends the file on connect and again whenever it changed.
// It holds thinker names, counts and cost, no error text, so every login may read it (docs/adr/0291).
export async function GET(request: Request, context: RouteContext<"/api/[repo]/status">) {
  if (!(await currentViewer())) return Response.json({ error: "login required" }, { status: 401 });
  const { repo } = await context.params;
  if (!safe(repo)) return Response.json({ error: "unknown repository" }, { status: 404 });
  const file = path.join(resultsDir(), `${repo}.status.json`);
  const encoder = new TextEncoder();
  let timers: NodeJS.Timeout[] = [];
  const stop = () => {
    timers.forEach(clearInterval);
    timers = [];
  };

  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      let seen: string | null = null;
      const send = (text: string) => {
        try {
          controller.enqueue(encoder.encode(text));
        } catch {
          stop(); // the reader is gone
        }
      };
      const look = async () => {
        let now = "null"; // no file: no round was followed yet
        try {
          now = JSON.stringify(JSON.parse(await readFile(file, "utf8")));
        } catch {
          // missing or unreadable: the page shows the state of the export
        }
        if (now !== seen) {
          seen = now;
          send(`data: ${now}\n\n`);
        }
      };
      void look();
      timers = [
        setInterval(() => void look(), LOOK_EVERY_MS),
        // a comment line, so a proxy does not close a connection on which nothing changes
        setInterval(() => send(": still here\n\n"), BEAT_EVERY_MS),
      ];
      request.signal.addEventListener("abort", () => {
        stop();
        try {
          controller.close();
        } catch {
          // closed already
        }
      });
    },
    cancel: stop,
  });

  return new Response(stream, {
    headers: {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache, no-transform",
      Connection: "keep-alive",
      "X-Accel-Buffering": "no", // nginx passes each event on at once
    },
  });
}
