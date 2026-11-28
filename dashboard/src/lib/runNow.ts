import "server-only";

import { spawn } from "node:child_process";
import { appendFileSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";

import { askEnvironment, checkyRoot } from "./ask";
import { resultsDir, safe } from "./board";
import { reviewCommand } from "./review";

// Starts a command that works on the board of a repository, in the background. Three of them:
// - "checky watch <repo> --once": fetch the sources, then run every thinker that has new input, and write the
//   export. It forces nothing: a round without new input ends after seconds.
// - "checky rebuild <repo>": set the board aside and run everything again from nothing.
// - "checky restore <repo> <backup>": put a board that was set aside back in place.
// A round can take long and can call models, so the page follows it through the status file.

const RUNNING_KEY = Symbol.for("checky.runNow.running");
const TIMEOUT_MS = 2 * 60 * 60 * 1000;

function runningNow(): Set<string> {
  const holder = globalThis as unknown as Record<symbol, Set<string> | undefined>;
  return (holder[RUNNING_KEY] ??= new Set());
}

/** A round that this server started for the repository has not ended yet. */
export function roundRunning(repo: string): boolean {
  return runningNow().has(repo);
}

/** The id of a backup, as `checky restore` takes it. Checked before it becomes an argument of a command. */
export const BACKUP_ID = /^\d{8}T\d{6}Z(-\d+)?$/;

export type BoardCommand = { name: "round" } | { name: "rebuild" } | { name: "restore"; backup: string };

/** How a command that this page started went: written when it starts and again when it ends. */
export interface CommandRecord {
  /** The command line without the program, for example "rebuild artemis". */
  command: string;
  started_at: string;
  /** null while it runs. */
  ended_at: string | null;
  /** Exit code. null while it runs, and for a command that could not start or was stopped. */
  code: number | null;
  /** Why it did not end well, in one line. null for a command that ended with code 0, or still runs. */
  problem: string | null;
  /** The last lines the command printed, to both streams. */
  tail: string;
}

const TAIL_CHARS = 6000;
const recordFile = (repo: string) => path.join(resultsDir(), `${repo}.command.json`);
const logFile = (repo: string) => path.join(resultsDir(), `${repo}.command.log`);

/** The last command this page started for the repository, or null. For an admin: the output can name paths. */
export function lastCommand(repo: string): CommandRecord | null {
  if (!safe(repo)) return null;
  try {
    const data: unknown = JSON.parse(readFileSync(recordFile(repo), "utf8"));
    return typeof data === "object" && data !== null && typeof (data as CommandRecord).command === "string" ? (data as CommandRecord) : null;
  } catch {
    return null;
  }
}

/** Starts the command and returns at once. Returns why it did not start, or null. */
export function startRound(repo: string, command: BoardCommand = { name: "round" }): string | null {
  if (roundRunning(repo)) return "A round of this repository is already under way.";
  const [program = "uv", ...first] = reviewCommand();
  // the same program as for a verdict, with the other command name
  const words = command.name === "round" ? ["watch", repo, "--once"] : command.name === "rebuild" ? ["rebuild", repo] : ["restore", repo, command.backup];
  const args = [...first.slice(0, -1), ...words];
  runningNow().add(repo);

  // Everything the command prints goes to three places: the log of this server (docker logs), a log file
  // beside the export, and the record that the runs page shows. Without that a command that fails in the
  // background leaves no trace (docs/adr/0293).
  const record: CommandRecord = { command: words.join(" "), started_at: new Date().toISOString(), ended_at: null, code: null, problem: null, tail: "" };
  const save = () => {
    try {
      writeFileSync(recordFile(repo), JSON.stringify(record));
    } catch (error) {
      console.error(`[checky ${record.command}] the record could not be written: ${String(error)}`);
    }
  };
  const print = (text: string) => {
    record.tail = (record.tail + text).slice(-TAIL_CHARS);
    process.stdout.write(text.replace(/^(?=.)/gm, `[checky ${record.command}] `));
    try {
      appendFileSync(logFile(repo), text);
    } catch {
      // the log file is a help, the record and the server log still have the text
    }
  };
  print(`${record.started_at} started: ${program} ${args.join(" ")}\n`);
  save();

  // PYTHONUNBUFFERED: a line reaches the log when it is printed, not when the command ends
  const child = spawn(/* turbopackIgnore: true */ program, args, { cwd: checkyRoot(), env: { ...askEnvironment(), PYTHONUNBUFFERED: "1" }, shell: false, windowsHide: true, stdio: ["ignore", "pipe", "pipe"] });
  const timer = setTimeout(() => child.kill(), TIMEOUT_MS);
  let saving: NodeJS.Timeout | null = null;
  const onData = (chunk: Buffer) => {
    print(chunk.toString("utf8"));
    saving ??= setTimeout(() => {
      saving = null;
      save();
    }, 2000);
  };
  child.stdout.on("data", onData);
  child.stderr.on("data", onData);
  let done = false;
  const ended = (code: number | null, problem: string | null) => {
    if (done) return; // "error" and "close" can both fire
    done = true;
    clearTimeout(timer);
    if (saving) clearTimeout(saving);
    runningNow().delete(repo);
    Object.assign(record, { ended_at: new Date().toISOString(), code, problem });
    print(`${record.ended_at} ended: ${problem ?? "code 0"}\n`);
    save();
  };
  child.on("error", (error) => ended(null, `the command could not start: ${error.message}`));
  child.on("close", (code, signal) => ended(code, code === 0 ? null : signal ? `the command was stopped by ${signal}` : `the command ended with code ${code}`));
  return null;
}
