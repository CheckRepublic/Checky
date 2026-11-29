import { readFile } from "node:fs/promises";
import path from "node:path";

import { QUESTION_THINKERS, resultsDir, safe } from "@/lib/board";
import type { LiveMessage, LiveStatus } from "@/lib/liveStatus";
import { lastCommand } from "@/lib/runNow";
import { canReview, currentViewer } from "@/lib/viewer";

export const dynamic = "force-dynamic";

const LOOK_EVERY_MS = 500;
const BEAT_EVERY_MS = 15_000;

// What a round does right now, as server-sent events. The runner is another process and writes the status
// file of the repo beside the export. This route sends it on connect and again whenever it changed, with the
// last command the page started. Every login gets the status. Like the runs page, it hides the error of a
// question thinker from all but an admin, and only an admin gets the command with its output (docs/adr/0294).
export async function GET(request: Request, context: RouteContext<"/api/[repo]/status">) {
  const viewer = await currentViewer();
  if (!viewer) return Response.json({ error: "login required" }, { status: 401 });
  const admin = canReview(viewer.role);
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
        let status: LiveStatus | null = null; // no file: no round was followed yet
        try {
          status = JSON.parse(await readFile(file, "utf8")) as LiveStatus;
        } catch {
          // missing, or caught in the moment of a rename: the page shows the state of the export
        }
        if (status && !admin && Array.isArray(status.events)) {
          status = { ...status, events: status.events.map((event) => (QUESTION_THINKERS.has(event.thinker) && event.error ? { ...event, error: "failed (the details are shown to admins)" } : event)) };
        }
        const message: LiveMessage = { status, command: admin ? lastCommand(repo) : null };
        const now = JSON.stringify(message);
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
