import "server-only";

import { spawn } from "node:child_process";

import { askEnvironment, checkyRoot } from "./ask";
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

/** Starts the command and returns at once. Returns why it did not start, or null. */
export function startRound(repo: string, command: BoardCommand = { name: "round" }): string | null {
  if (roundRunning(repo)) return "A round of this repository is already under way.";
  const [program = "uv", ...first] = reviewCommand();
  // the same program as for a verdict, with the other command name
  const words = command.name === "round" ? ["watch", repo, "--once"] : command.name === "rebuild" ? ["rebuild", repo] : ["restore", repo, command.backup];
  const args = [...first.slice(0, -1), ...words];
  runningNow().add(repo);
  let errors = "";
  const child = spawn(/* turbopackIgnore: true */ program, args, { cwd: checkyRoot(), env: askEnvironment(), shell: false, windowsHide: true, stdio: ["ignore", "ignore", "pipe"] });
  const timer = setTimeout(() => child.kill(), TIMEOUT_MS);
  child.stderr.on("data", (chunk: Buffer) => {
    errors = (errors + chunk.toString("utf8")).slice(-2000);
  });
  const ended = (problem: string | null) => {
    clearTimeout(timer);
    runningNow().delete(repo);
    if (problem) console.error(`[run-now ${repo}] ${problem}`);
  };
  child.on("error", (error) => ended(`the command could not start: ${error.message}`));
  child.on("close", (code) => ended(code === 0 ? null : `the command ended with code ${code}. ${errors.trim().slice(0, 400)}`));
  return null;
}
