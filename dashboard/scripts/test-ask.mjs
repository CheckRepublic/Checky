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

import { isBusy, limitAsk } from "../src/lib/askThrottle.ts";

const dashboard = fileURLToPath(new URL("..", import.meta.url));
const answer = "n_regression_answer";
let directory, server, origin, old, current, oldSpan, historicalMetricId;
let graphHistory;
let violatedDecisionId;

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
  const metrics = await readNotes("metric.value");
  const [oldMetric] = metrics.notes;
  oldMetric.current = false;
  await writeNotes("metric.value", metrics);

  const adrs = await readNotes("adr");
  const [decision] = adrs.notes;
  violatedDecisionId = decision.id;
  decision.subject.push({ type: "module", ref: "course" });
  const outside = { ...decision, id: "n_other_decision", subject: [{ type: "module", ref: "other" }],
    payload: { ...decision.payload, adr_id: "test-other", title: "Decision from another module" } };
  const future = { ...decision, id: "n_later_decision", valid_from: "2026-06-01T14:00:00Z",
    payload: { ...decision.payload, adr_id: "test-later", title: "Decision after the cutoff", date: "2026-06-01" } };
  adrs.notes.push(outside, future);
  await writeNotes("adr", adrs);
  const decisionIds = adrs.notes.map((note) => note.id);

  const candidates = await readNotes("finding.candidate");
  const manifestPath = path.join(notesDir, "../manifest.json");
  const manifest = JSON.parse(await readFile(manifestPath, "utf8"));
  const head = manifest.snapshots.at(-1);
  const violation = { ...candidates.notes.find((note) => note.frame === head.frame), id: "n_test_violation",
    frame: head.frame, valid_from: head.date, current: true,
    payload: { detector: "rule_violation", title: "Test head violation" } };
  candidates.notes.push(violation);
  await writeNotes("finding.candidate", candidates);
  const relationsPath = path.join(notesDir, "../relations.json");
  const relations = JSON.parse(await readFile(relationsPath, "utf8"));
  relations.push({ from: violation.id, to: decision.id, type: "violates", selector: "", confidence: null });
  await writeFile(relationsPath, JSON.stringify(relations));
  const question = (id, payload) => ({ id, kind: "question", current: true, valid_from: "2026-11-28T00:00:00Z", payload });
  const view = (id, blocks, question) => ({ id, kind: "answer", thinker: "answer.agent", level: 4,
    summary: "Regression answer", current: true, payload: { title: "Regression answer", blocks, persona: "cto", question } });
  const timeline = { component: "AdrTimeline", notes: decisionIds };

  const graphs = await readNotes("code.dependency_graph");
  const previousGraph = graphs.notes.find((note) => note.frame === head.frame);
  const nextCommit = "123456789abc0000000000000000000000000000";
  const next = { ...head, commit: nextCommit, frame: "snap:" + nextCommit.slice(0, 12), date: "2026-12-01T12:00:00Z" };
  const nextGraph = { ...previousGraph, id: "n_next_head_graph", frame: next.frame, valid_from: next.date,
    payload: { ...previousGraph.payload, commit: next.commit } };
  graphs.notes.push(nextGraph);
  await writeNotes("code.dependency_graph", graphs);

  const pair = manifest.pairs.at(-1);
  const graphFrames = { ["snapshot:" + head.label]: head.frame, ["pair:" + pair.label]: pair.frame };
  const graphAnswers = [
    ["n_historical_map", { component: "ModuleMap", snapshot: head.label }, "snapshot"],
    ["n_historical_focus", { component: "GraphFocus", module: "course", snapshot: head.label }, "snapshot"],
    ["n_historical_diff", { component: "DiffGraph", pair: pair.label }, "pair"],
  ];
  graphHistory = { manifestPath, manifest, head, next, pair, previousGraph, nextGraph, graphAnswers };
  await writeNotes("question", { notes: [
    question("n_scope_and_time", { scope: "module:course", as_of: "2026-06-01T12:00:00Z" }),
    question("n_day_cutoff", { as_of: "2026-06-01" }),
    question("n_scope_only", { scope: "module:course" }),
    question("n_historical_graphs", { as_of: "2026-11-30" }),
  ] });
  await writeNotes("answer", { notes: [
    view(answer, blocks),
    view("n_query_answer", [{ component: "Tabs", tabs: [{ title: "Metrics", blocks: [
      { component: "Table", query: { kind: "metric.value", where: { id: oldMetric.id } }, columns: ["summary"] },
    ] }] }]),
    view("n_bounded_timeline", [timeline], "n_scope_and_time"),
    view("n_day_timeline", [timeline], "n_day_cutoff"),
    view("n_filtered_timeline", [{ component: "AdrTimeline", notes: [future.id] }], "n_scope_and_time"),
    view("n_missing_timeline", [{ component: "AdrTimeline", notes: ["n_missing_decision"] }], "n_scope_and_time"),
    view("n_implicit_timeline", [{ component: "AdrTimeline" }], "n_scope_only"),
    view("n_empty_timeline", [{ component: "AdrTimeline", notes: [] }]),
    ...graphAnswers.map(([id, block]) => {
      const answer = view(id, [{ component: "Stack", blocks: [block] }], "n_historical_graphs");
      answer.payload.graph_frames = graphFrames;
      return answer;
    }),
  ] });
  historicalMetricId = oldMetric.id;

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

test("each repository admits four commands at once, with an interval between starts only when one is set", async (t) => {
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
  // four jury members ask at the same moment: all four start, the fifth is refused
  const held = [1, 2, 3, 4].map(() => Promise.withResolvers());
  const running = held.map((gate) => limitAsk("sample", async () => {
    await start("sample");
    return gate.promise;
  }));
  assert.equal(isBusy("sample"), true);
  assert.match(await limitAsk("sample", () => start("sample")), /4 questions are being answered/);
  assert.deepEqual(await limitAsk("sample-b", () => start("sample-b")), { repo: "sample-b" });
  held[0].resolve({ repo: "sample" });
  await running[0];
  assert.equal(isBusy("sample"), false);
  assert.deepEqual(await limitAsk("sample", () => start("sample")), { repo: "sample" });  // a free place, no interval
  for (const gate of held.slice(1)) gate.resolve({ repo: "sample" });
  await Promise.all(running);
  process.env.CHECKY_ASK_MIN_INTERVAL_MS = "20";
  now = 10;
  assert.match(await limitAsk("sample", () => start("sample")), /before asking again/);
  now = 20;
  await assert.rejects(limitAsk("sample", async () => { throw new Error("command failed"); }), /command failed/);
  now = 40;
  assert.deepEqual(await limitAsk("sample", () => start("sample")), { repo: "sample" });
  assert.deepEqual(spawned, ["sample", "sample", "sample", "sample", "sample-b", "sample", "sample"]);
});

test("a literal query id links to its replaced note even when the table is empty", async () => {
  const html = await page("sample", "ask?answer=n_query_answer");
  assert.match(html, /1 of the notes this answer shows was replaced since it was written/);
  assert.ok(html.includes("/sample/notes/" + historicalMetricId));
  assert.match(html, /No note matches this query/);
});

test("a constrained timeline shows only matching named decisions and omits violations", async () => {
  const bounded = await page("sample", "ask?answer=n_bounded_timeline");
  assert.match(bounded, /Exam reads lecture data through course/);
  assert.doesNotMatch(bounded, /Decision from another module|Decision after the cutoff|Violated by/);
  const inclusiveDay = await page("sample", "ask?answer=n_day_timeline");
  assert.match(inclusiveDay, /Decision from another module/);
  assert.match(inclusiveDay, /Decision after the cutoff/);
  assert.doesNotMatch(inclusiveDay, /Violated by/);

  for (const id of ["n_implicit_timeline", "n_empty_timeline"]) {
    const empty = await page("sample", "ask?answer=" + id);
    assert.doesNotMatch(empty, /Exam reads lecture data through course|Violated by/);
  }
  const decisionPage = await page("sample", "adrs/" + violatedDecisionId);
  assert.match(decisionPage, /Violated at \S+ by/);
  assert.match(decisionPage, /Test head violation/);
});


test("an empty timeline distinguishes filtered decisions from missing IDs", async () => {
  const filtered = await page("sample", "ask?answer=n_filtered_timeline");
  assert.match(filtered, /No decision matches this view\./);
  assert.doesNotMatch(filtered, /Decision after the cutoff|None of the named decisions is in the export/);

  const missing = await page("sample", "ask?answer=n_missing_timeline");
  assert.match(missing, /None of the named decisions is in the export\./);
  assert.doesNotMatch(missing, /No decision matches this view/);
});

test("a historical graph follows its recorded frame when head moves", async () => {
  const { manifestPath, manifest, head, next, pair, previousGraph, nextGraph, graphAnswers } = graphHistory;
  const notesHref = (note) => "/sample/notes/" + note.id;
  const loadAnswer = (id) => page("sample", "ask?answer=" + id);
  const checkGraph = async (id, label) => {
    const html = await loadAnswer(id);
    assert.ok(html.includes(notesHref(previousGraph)), id + " links to the recorded graph");
    assert.ok(!html.includes(notesHref(nextGraph)), id + " does not link to the new head graph");
    assert.ok(html.includes(id === "n_historical_diff" ? `dependency graph of ${label}` : `snapshot=${label}`), id + " uses the current label of the recorded frame");
  };

  for (const [id] of graphAnswers) await checkGraph(id, head.label);
  const older = { ...head, label: "t1" };
  const olderPair = { ...pair, label: "t0..t1", to_label: older.label };
  const nextPair = { ...pair, frame: pair.frame.split("..")[0] + ".." + next.commit.slice(0, 12), to: next.commit };
  const moved = { ...manifest, snapshots: [...manifest.snapshots.slice(0, -1), older, next],
    pairs: [...manifest.pairs.slice(0, -1), olderPair, nextPair] };
  try {
    await writeFile(manifestPath, JSON.stringify(moved));
    for (const [id] of graphAnswers) await checkGraph(id, older.label);

    // Light frames still appear in the manifest but no longer have full graph data.
    older.key = false;
    olderPair.key = false;
    await writeFile(manifestPath, JSON.stringify(moved));
    for (const [id, , type] of graphAnswers) {
      const html = await loadAnswer(id);
      assert.ok(html.includes(`The graph of the recorded ${type} is no longer in the export.`), id);
      assert.ok(!html.includes(notesHref(previousGraph)), id);
      assert.ok(!html.includes(notesHref(nextGraph)), id);
    }
  } finally {
    await writeFile(manifestPath, JSON.stringify(manifest));
  }
});
