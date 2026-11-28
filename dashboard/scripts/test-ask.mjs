// Regression tests against the production dashboard. Run pnpm build first.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { cp, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { after, before, test } from "node:test";
import { setTimeout } from "node:timers/promises";
import { fileURLToPath } from "node:url";

import { limitAsk } from "../src/lib/askThrottle.ts";

const dashboard = fileURLToPath(new URL("..", import.meta.url));
const answer = "n_regression_answer";
let directory, server, origin, old, current, oldSpan;

async function waitFor(check, timeout = 10_000) {
  const deadline = performance.now() + timeout;
  do {
    const result = await check();
    if (result) return result;
    await setTimeout(20);
  } while (performance.now() < deadline);
  throw new Error("Timed out waiting for the dashboard or the fake ask");
}

before(async () => {
  directory = await mkdtemp(path.join(tmpdir(), "checky-test-ask-"));
  const results = path.join(directory, "results");
  await cp(path.join(dashboard, "sample-results"), results, { recursive: true });
  const notesDir = path.join(results, "sample", "notes");
  const readNotes = async (kind) => JSON.parse(await readFile(path.join(notesDir, kind + ".json"), "utf8"));
  const writeNotes = (kind, data) => writeFile(path.join(notesDir, kind + ".json"), JSON.stringify(data));

  const ranks = await readNotes("finding.ranked");
  const ordered = [...ranks.notes].sort((a, b) => a.payload.rank - b.payload.rank);
  [old, current] = ordered;
  old.current = false;
  current.payload = { ...current.payload, testSeries: "negative", testValue: -5 };
  ordered[2].payload = { ...ordered[2].payload, testSeries: "positive", testValue: 20 };
  await writeNotes("finding.ranked", ranks);

  const spans = await readNotes("code.span");
  [oldSpan] = spans.notes;
  oldSpan.current = false;
  await writeNotes("code.span", spans);
  const blocks = [
    { component: "FindingList", notes: [old.id, current.id] },
    { component: "Stack", blocks: [{ component: "CodeExcerpt", note: oldSpan.id }, { component: "Text", text: "Cited twice.", notes: [old.id] }] },
    { component: "Chart", mark: "bar", query: { kind: "finding.ranked" }, x: "title", y: "testValue", color: "testSeries" },
  ];
  await writeNotes("answer", { notes: [{ id: answer, kind: "answer", thinker: "answer.agent", level: 4,
    summary: "Regression answer", current: true, payload: { title: "Regression answer", blocks, persona: "cto" } }] });

  server = spawn(process.execPath, [path.join(dashboard, "node_modules/next/dist/bin/next"), "start", "--hostname", "127.0.0.1", "--port", "0"], {
    cwd: dashboard,
    env: {
      ...process.env,
      CHECKY_RESULTS_DIR: results,
      CHECKY_LLM_MODE: "fake",
      NEXT_TELEMETRY_DISABLED: "1",
    },
  });
  let output = "";
  server.stdout.on("data", (chunk) => { output += chunk; });
  server.stderr.on("data", (chunk) => { output += chunk; });
  await waitFor(() => {
    if (server.exitCode !== null) throw new Error(output);
    if (!output.includes("Ready in")) return null;
    origin = output.match(/http:\/\/127\.0\.0\.1:\d+/)?.[0];
    return origin;
  });
});

after(async () => {
  if (server && server.exitCode === null && server.signalCode === null) {
    const stopped = once(server, "exit");
    const force = globalThis.setTimeout(() => server.kill("SIGKILL"), 2000);
    server.kill();
    await stopped;
    clearTimeout(force);
  }
  if (directory) await rm(directory, { recursive: true, force: true });
});

async function page(repo, suffix = "ask") {
  const response = await fetch(origin + "/" + repo + "/" + suffix, { headers: { connection: "close" }, signal: AbortSignal.timeout(10_000) });
  assert.equal(response.status, 200);
  const html = await response.text();
  return html.replace(/<script\b[^>]*>[\s\S]*?<\/script>|<!--[\s\S]*?-->/g, "");
}

test("an answer keeps replaced rows, links all historical evidence, and deduplicates cites", async () => {
  const html = await page("sample", "ask?answer=" + answer);
  assert.match(html, /2 of the notes this answer shows were replaced since it was written/);
  assert.ok(html.includes("/sample/notes/" + oldSpan.id));
  assert.ok(new RegExp("/sample/notes/" + old.id + "[^>]*>[^<]*</a><div[^>]*><span[^>]*>replaced").test(html),
    "the historical finding row includes a note link followed by its replaced label");
  assert.ok(html.includes("/sample/findings/" + current.id));
  assert.doesNotMatch(await page("sample", "findings"), /2 of the notes this answer shows/);
});

test("bar facets use one signed scale", async () => {
  const html = await page("sample", "ask?answer=" + answer);
  assert.match(html, /left:0\.00%;width:20\.00%/);
  assert.match(html, /left:20\.00%;width:80\.00%/);
});

test("each repository admits one command, with a configurable interval between starts", async (t) => {
  let now = 0;
  t.mock.method(performance, "now", () => now);
  const previous = process.env.CHECKY_ASK_MIN_INTERVAL_MS;
  delete process.env.CHECKY_ASK_MIN_INTERVAL_MS;
  t.after(() => {
    if (previous === undefined) delete process.env.CHECKY_ASK_MIN_INTERVAL_MS;
    else process.env.CHECKY_ASK_MIN_INTERVAL_MS = previous;
  });

  const spawned = [];
  const start = (repo) => {
    spawned.push(repo);
    return Promise.resolve({ repo });
  };
  const held = Promise.withResolvers();
  const first = limitAsk("sample", async () => {
    await start("sample");
    return held.promise;
  });
  assert.match(await limitAsk("sample", () => start("sample")), /Another question is being answered/);
  assert.deepEqual(await limitAsk("sample-b", () => start("sample-b")), { repo: "sample-b" });
  held.resolve({ repo: "sample" });
  await first;
  now = 2999;
  assert.match(await limitAsk("sample", () => start("sample")), /before asking again/);
  now = 3000;
  assert.deepEqual(await limitAsk("sample", () => start("sample")), { repo: "sample" });
  process.env.CHECKY_ASK_MIN_INTERVAL_MS = "20";
  now = 3020;
  await assert.rejects(limitAsk("sample", async () => { throw new Error("command failed"); }), /command failed/);
  now = 3040;
  assert.deepEqual(await limitAsk("sample", () => start("sample")), { repo: "sample" });
  assert.deepEqual(spawned, ["sample", "sample-b", "sample", "sample"]);
});
