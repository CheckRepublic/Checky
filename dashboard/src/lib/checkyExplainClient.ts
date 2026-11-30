// What Checky says at a box, in the browser (docs/adr/0305). The line comes from a model on the server
// (/api/[repo]/explain); this module keeps the lines of this tab, so a stop he visits again, or one
// that was prefetched, is there at once. It imports nothing, so the tests can load it in Node.

export interface ExplainBox {
  title: string;
  /** The visible text of the box: boxContext(title, lines) of lib/checkyBoxes.ts. */
  text: string;
  /** The page or view the box is on, for example "briefing". */
  page?: string;
  /** The row that stands out and why (checkyNotice.ts): the line is then the notice of the box (docs/adr/0302). */
  notable?: string;
}

/** What he says while the line is on its way. */
export const THINKING_LINE = "Let me look…";

/** The server takes at most this much box text, and this much of the row that stands out. */
const MAX_TEXT = 2000;
const MAX_NOTABLE = 600;
/** A line that takes longer is given up; the server keeps writing it, so the next visit has it. */
const TIMEOUT_MS = 12_000;
/**
 * How long Checky waits for a line at a stop before he says the line of the box (boxLine) instead. Opus at
 * effort low took 1.7 to 4.6 s model time on Artemis, plus about 0.4 s for the command: 6 s left too little
 * room for the slow one (docs/adr/0305). A prefetched stop and the notice have their line long before.
 */
export const WAIT_MS = 8000;
/** How many of the next stops one prefetch warms. */
const PREFETCH = 3;
const TAB_LIMIT = 300;

/** The lines of this tab: the request, and the line once it came. */
const lines = new Map<string, { pending: Promise<string | null>; line: string | null }>();

function keyOf(repo: string, box: ExplainBox, persona: string): string {
  return [repo, persona, box.title, box.page ?? "", box.text.slice(0, MAX_TEXT), (box.notable ?? "").slice(0, MAX_NOTABLE)].join("\u0000");
}

async function fetchLine(repo: string, box: ExplainBox, persona: string, fetcher: typeof fetch): Promise<string | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    const response = await fetcher(`/api/${encodeURIComponent(repo)}/explain`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        title: box.title,
        text: box.text.slice(0, MAX_TEXT),
        page: box.page ?? "",
        ...(box.notable ? { notable: box.notable.slice(0, MAX_NOTABLE) } : {}),
        persona,
      }),
      signal: controller.signal,
    });
    if (!response.ok) return null;
    const data: unknown = await response.json();
    if (data && typeof data === "object" && (data as { ok?: unknown }).ok === true) {
      const line = (data as { line?: unknown }).line;
      return typeof line === "string" && line.trim() ? line.trim() : null;
    }
    return null;
  } catch {
    return null; // offline, aborted after TIMEOUT_MS, or no JSON
  } finally {
    clearTimeout(timer);
  }
}

/**
 * The line for a box, or null when there is none (no login, a limit, the model failed, over 12 s). Asks the
 * server once per box and tab; calls for the same box while it is on its way share the request. A null is
 * not kept, so the next visit asks again.
 */
export function explainLine(repo: string, box: ExplainBox, persona: string, fetcher: typeof fetch = fetch): Promise<string | null> {
  if (!box.title.trim()) return Promise.resolve(null);
  const key = keyOf(repo, box, persona);
  const known = lines.get(key);
  if (known) return known.pending;
  const entry: { pending: Promise<string | null>; line: string | null } = { pending: fetchLine(repo, box, persona, fetcher), line: null };
  lines.set(key, entry);
  void entry.pending.then((line) => {
    if (line === null) lines.delete(key);
    else entry.line = line;
  });
  while (lines.size > TAB_LIMIT) {
    const oldest = lines.keys().next().value;
    if (oldest === undefined) break;
    lines.delete(oldest);
  }
  return entry.pending;
}

/** The line of a box when this tab has it already, so he can say it at once. null while it is on its way. */
export function knownLine(repo: string, box: ExplainBox, persona: string): string | null {
  return lines.get(keyOf(repo, box, persona))?.line ?? null;
}

/**
 * The line of a box, or null when none came within `waitMs`: then he says the line of the box instead.
 * The request goes on, so the line is there on the next visit.
 */
export function explainWithin(repo: string, box: ExplainBox, persona: string, waitMs: number = WAIT_MS, fetcher: typeof fetch = fetch): Promise<string | null> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => resolve(null), waitMs);
    void explainLine(repo, box, persona, fetcher).then((line) => {
      clearTimeout(timer);
      resolve(line);
    });
  });
}

/** Starts the lines of the next stops, so they are ready when he gets there. Only the first three are warmed. */
export function prefetch(repo: string, boxes: readonly ExplainBox[], persona: string, fetcher: typeof fetch = fetch): void {
  for (const box of boxes.slice(0, PREFETCH)) void explainLine(repo, box, persona, fetcher);
}
