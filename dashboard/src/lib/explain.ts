import "server-only";

import { createHash } from "node:crypto";
import { execFile } from "node:child_process";

import { askEnvironment, checkyRoot, configured, parseOutput } from "./ask";
import { cleanQuestion } from "./askLimits";
import { authEnabled, type Viewer } from "./auth";
import { listRepos } from "./board";
import { parsePersona, type Persona } from "./persona";
import { hit, over } from "./rateLimit";

// What Checky says at a box, written by a model from the box's own text (docs/adr/0305). The page sends
// the title and the visible text, and for a notice the row that stands out (docs/adr/0302); "checky
// explain" makes one request and prints one line. The line depends only on that input, so it is kept here
// for every later visitor.

export interface ExplainInput {
  title: string;
  /** The visible text of the box, as boxContext builds it. */
  text: string;
  /** The page or view the box is on, for example "briefing". */
  page?: string;
  persona?: string;
  /** The row that stands out and why, for the notice (lib/checkyNotice.ts). */
  notable?: string;
}

export type ExplainResult = { ok: true; line: string } | { ok: false };

export const MAX_TITLE = 200;
export const MAX_TEXT = 2000;
export const MAX_NOTABLE = 600;
const MAX_PAGE = 60;

/** One box line takes 2 to 3.5 s on Opus at effort low; a process that hangs must not hold a slot for long. */
const TIMEOUT_MS = 20_000;
/** Processes at once. A tour stop with its prefetches is about three. */
const MAX_RUNNING = 4;
/** Requests that may wait for a slot. More than this means a flood: they fail at once. */
const MAX_WAITING = 24;
/** Cache misses per login and for all logins. Cache hits are free. A line costs about 0.005 USD on Opus. */
const PER_LOGIN = { limit: 30, windowMs: 60_000 };
const ALL_LOGINS = { limit: 300, windowMs: 60_000 };
const CACHE_LIMIT = 500;

/**
 * Program and first arguments of a "checky" command beside "ask": "explain" here, "chat" for the quick
 * answer (lib/quickAnswer.ts). Where CHECKY_ASK_CMD names the command line ("... checky ask"), the same
 * program is used with the other command. Another CHECKY_ASK_CMD is a test script, such as
 * scripts/fake-ask.mjs: it gets the command as its first argument. Without one: uv run checky <command>.
 */
export function checkyCommand(command: "explain" | "chat"): string[] {
  const custom = configured();
  if (custom && custom.at(-1) === "ask") return [...custom.slice(0, -1), command];
  if (custom) return [...custom, command];
  return ["uv", "run", "checky", command];
}

/** Program and first arguments of "checky explain". */
export function explainCommand(): string[] {
  return checkyCommand("explain");
}

/** The box text with its lines kept: control characters out, space inside a line folded, empty lines dropped. */
function cleanText(value: unknown, max: number = MAX_TEXT): string {
  if (typeof value !== "string") return "";
  return value
    .replace(/[\u0000-\u0009\u000b-\u001f\u007f]+/g, " ")
    .split("\n")
    .map((line) => line.replace(/\s+/g, " ").trim())
    .filter(Boolean)
    .join("\n")
    .slice(0, max);
}

interface Clean {
  title: string;
  text: string;
  page: string;
  notable: string;
  persona: Persona;
}

function cleanInput(input: unknown): Clean | null {
  if (!input || typeof input !== "object") return null;
  const raw = input as Record<string, unknown>;
  const title = cleanQuestion(raw.title).slice(0, MAX_TITLE);
  if (!title) return null;
  return {
    title,
    text: cleanText(raw.text),
    page: cleanQuestion(raw.page).slice(0, MAX_PAGE),
    notable: cleanText(raw.notable, MAX_NOTABLE),
    persona: parsePersona(typeof raw.persona === "string" ? raw.persona : null),
  };
}

/**
 * The page and the row that stands out are part of the prompt, so they are part of the key: the same box
 * text on another page may mean another thing, and a notice is another line than the box line.
 */
function cacheKey(repo: string, box: Clean): string {
  const hash = createHash("sha256").update(`${box.page}\n${box.text}\n\u0000${box.notable}`).digest("hex").slice(0, 32);
  return `${repo}\u0000${box.persona}\u0000${box.title}\u0000${hash}`;
}

// ---- memory of this server process -------------------------------------------------------------

interface Memory {
  lines: Map<string, string>;
  /** Lines being written now: a prefetch and the stop itself share one process. */
  pending: Map<string, Promise<string | null>>;
  running: number;
  waiting: Array<() => void>;
}

const MEMORY_KEY = Symbol.for("checky.explain");

function memory(): Memory {
  const holder = globalThis as unknown as Record<symbol, Memory | undefined>;
  let found = holder[MEMORY_KEY];
  if (!found) {
    found = { lines: new Map(), pending: new Map(), running: 0, waiting: [] };
    holder[MEMORY_KEY] = found;
  }
  return found;
}

/** A known line, moved to the young end of the cache. */
function recall(key: string): string | null {
  const { lines } = memory();
  const line = lines.get(key);
  if (line === undefined) return null;
  lines.delete(key);
  lines.set(key, line);
  return line;
}

function remember(key: string, line: string): void {
  const { lines } = memory();
  lines.set(key, line);
  while (lines.size > CACHE_LIMIT) {
    const oldest = lines.keys().next().value;
    if (oldest === undefined) break;
    lines.delete(oldest);
  }
}

/** Runs `job` when a slot is free. null when too many are waiting already. */
async function inSlot<T>(job: () => Promise<T>): Promise<T | null> {
  const state = memory();
  if (state.running >= MAX_RUNNING) {
    if (state.waiting.length >= MAX_WAITING) return null;
    // The slot is handed over by the job that ends, so `running` stays as it is.
    await new Promise<void>((resolve) => state.waiting.push(resolve));
  } else {
    state.running += 1;
  }
  try {
    return await job();
  } finally {
    const next = state.waiting.shift();
    if (next) next();
    else state.running -= 1;
  }
}

/** Runs the command for one box. The line, or null; the reason goes to the server log. Never throws. */
function runExplain(repo: string, box: Clean): Promise<string | null> {
  const [program = "uv", ...first] = explainCommand();
  // "--name=value": box text often starts with a dash ("-12%"), which would read as an option.
  const args = [...first, repo, `--title=${box.title}`, `--text=${box.text}`, `--page=${box.page}`, `--persona=${box.persona}`];
  if (box.notable) args.push(`--notable=${box.notable}`);
  args.push("--json");
  return new Promise((resolve) => {
    execFile(
      /* turbopackIgnore: true */ program,
      args,
      { cwd: checkyRoot(), env: askEnvironment(), timeout: TIMEOUT_MS, maxBuffer: 1024 * 1024, shell: false, windowsHide: true },
      (error, stdout, stderr) => {
        const data = parseOutput(String(stdout));
        const line = data && typeof data.line === "string" ? data.line.trim() : "";
        if (line) {
          resolve(line);
          return;
        }
        const reason = (data && typeof data.error === "string" && data.error) || String(stderr).trim().slice(0, 300) || error?.message || "no line";
        console.error(`[explain] ${repo} "${box.title}": ${reason}`);
        resolve(null);
      },
    );
  });
}

/**
 * The line Checky says at a box. Every logged-in viewer may get one, read-only logins too: it is part of
 * the guided tour and costs about 0.005 USD. A line that is known comes from memory; a new one counts
 * against the limits of the login and of all logins (none for admins and without login).
 */
export async function explainFor(viewer: Viewer | null, repo: string, input: unknown): Promise<ExplainResult> {
  if (!viewer) return { ok: false };
  const box = cleanInput(input);
  if (!box || typeof repo !== "string") return { ok: false };
  if (!(await listRepos()).some((entry) => entry.name === repo)) return { ok: false };

  const key = cacheKey(repo, box);
  const known = recall(key);
  if (known) return { ok: true, line: known };
  const state = memory();
  let pending = state.pending.get(key);
  if (!pending) {
    if (authEnabled() && viewer.role !== "admin") {
      const checks: Array<[string, number, number]> = [
        [`explain:login:${viewer.sub}`, PER_LOGIN.limit, PER_LOGIN.windowMs],
        ["explain:all", ALL_LOGINS.limit, ALL_LOGINS.windowMs],
      ];
      // Check every limit first and count only when all of them admit the request.
      if (checks.some(([name, limit, windowMs]) => over(name, limit, windowMs))) return { ok: false };
      for (const [name, limit, windowMs] of checks) hit(name, limit, windowMs);
    }
    pending = inSlot(() => runExplain(repo, box)).then((line) => line ?? null);
    state.pending.set(key, pending);
    void pending.then((line) => {
      state.pending.delete(key);
      if (line) remember(key, line);
    });
  }
  const line = await pending;
  return line ? { ok: true, line } : { ok: false };
}
