import assert from "node:assert/strict";
import { test } from "node:test";

const { parseLiveMessage } = await import("../src/lib/liveStatus.ts");
const { stopReason, layoutPipeline, pipelineEdges, replayRuns, roundSums, sourceId, thinkerStates } = await import("../src/lib/pipeline.ts");

const thinker = (id, level, frame, consumes, produces, detail = "key") => ({
  id, type: "deterministic", model_use: null, level, frame, detail, version: "1.0.0", produces,
  consumes: consumes.map((kind) => ({ kind: kind.replace("?", ""), optional: kind.endsWith("?") })),
});
const run = (name, frame_key, status, extra = {}) => ({
  thinker: name, version: "1.0.0", type: "deterministic", frame: frame_key, frame_key, status, input_tokens: 10, output_tokens: 2, cost_usd: 0.5,
  model: null, notes: 1, rejected: 0, error: null, rejections: [], current: true, started_at: "", finished_at: "", round: null, ...extra,
});

// a catalogue no page has ever seen: a made-up thinker on a made-up level, with a made-up status
const thinkers = [
  thinker("feed.moon", 0, "repo", [], ["moon.rock"]),
  thinker("weigh.rock", 1, "snapshot", ["moon.rock"], ["rock.weight"], "all"),
  thinker("dream.rock", 7, "pair", ["rock.weight", "moon.rock?"], ["dream"]),
];
const sources = [{ name: "the moon", thinkers: ["feed.moon"] }, { name: "a wish", thinkers: ["dream.rock", "gone.thinker"] }];
const manifest = {
  thinkers, sources, levels: [], rounds: [{ id: "r2", source: "watch", started_at: "2026-11-28T10:00:00Z", finished_at: "2026-11-28T10:05:00Z" }],
  board_kinds: { "moon.rock": 12 },
  all_snapshots: [{ frame: "snap:a", label: "t0" }, { frame: "snap:b", label: "head" }, { frame: "snap:q", label: "2025-01", key: false }],
  all_pairs: [{ frame: "pair:a..b", label: "t0..head" }],
  runs: [
    run("feed.moon", "repo", "done", { started_at: "2026-11-27T09:00:00Z", finished_at: "2026-11-27T09:00:01Z" }),
    run("weigh.rock", "snap:a", "failed", { error: "boom", started_at: "2026-11-27T09:00:02Z", finished_at: "2026-11-27T09:00:03Z" }),
    run("weigh.rock", "snap:a", "done", { round: "r2", started_at: "2026-11-28T10:00:01Z", finished_at: "2026-11-28T10:00:04Z" }),
    run("weigh.rock", "snap:q", "skipped", { round: "r2", started_at: "2026-11-28T10:00:05Z", finished_at: "2026-11-28T10:00:05Z" }),
    run("dream.rock", "pair:a..b", "levitating", { round: "r2", started_at: "2026-11-28T10:00:06Z", finished_at: "2026-11-28T10:04:00Z" }),
  ],
};

test("the state of a thinker is its last attempt per frame, and a new status passes through", () => {
  const [feed, weigh, dream] = thinkerStates(manifest);
  assert.deepEqual(feed.dots.map((dot) => [dot.label, dot.status]), [["repo", "done"]]);
  assert.deepEqual(feed.produces, [{ kind: "moon.rock", notes: 12 }]);
  // the failed attempt on t0 was followed by one that ended done, and head never ran
  assert.deepEqual(weigh.dots.map((dot) => [dot.label, dot.status]), [["t0", "done"], ["head", "never"]]);
  assert.deepEqual(weigh.light, { frames: 1, status: "waits" });
  assert.equal(weigh.runs.length, 3);
  assert.deepEqual(dream.dots.map((dot) => dot.status), ["levitating"]);
  assert.equal(dream.light, null, "a thinker with detail key runs on no light frame");
});

test("edges join writers and readers, and a first input points at its thinkers", () => {
  const edges = pipelineEdges(thinkers, sources);
  assert.deepEqual(edges.map((edge) => edge.id).sort(), [
    "feed.moon->dream.rock", "feed.moon->weigh.rock", "source:a wish->dream.rock", "source:the moon->feed.moon", "weigh.rock->dream.rock",
  ]);
  assert.equal(edges.find((edge) => edge.id === "feed.moon->dream.rock").optional, true);
  assert.equal(edges.find((edge) => edge.id === "weigh.rock->dream.rock").optional, false);
});

test("every level of the catalogue gets a column, in order, after the first inputs", () => {
  const layout = layoutPipeline(thinkers, sources);
  assert.deepEqual(layout.labels.map((label) => label.level), [0, 1, 7]);
  const x = (id) => layout.nodes.get(id).x;
  assert.ok(x(sourceId("the moon")) < x("feed.moon") && x("feed.moon") < x("weigh.rock") && x("weigh.rock") < x("dream.rock"));
  assert.ok(layout.nodes.get(sourceId("a wish")).y > layout.nodes.get(sourceId("the moon")).y);
  // a level with very many thinkers is split into columns instead of growing downward without end
  const many = Array.from({ length: 40 }, (_, index) => thinker(`t${index}`, 2, "repo", [], []));
  const wide = layoutPipeline(many, []);
  assert.equal(new Set([...wide.nodes.values()].map((node) => node.x)).size, 3);
  assert.equal(wide.labels.length, 1);
});

test("runs are summed per round, and runs from before rounds by day", () => {
  const sums = roundSums(manifest);
  assert.deepEqual(sums.map((sum) => [sum.id, sum.runs.length, sum.cost_usd, sum.trouble]), [["r2", 3, 1.5, 2], ["day:2026-11-27", 2, 1, 1]]);
  assert.equal(sums[0].label, "watch");
  assert.deepEqual(replayRuns(manifest).runs.map((item) => item.thinker), ["weigh.rock", "weigh.rock", "dream.rock"]);
  assert.equal(replayRuns({ runs: [run("x", "repo", "done")], rounds: [] }), null, "no times, nothing to replay");
  // without rounds a replay plays the last stretch of runs, not the whole day
  const at = (thinkerId, start, end) => run(thinkerId, "repo", "done", { started_at: `2026-11-28T${start}Z`, finished_at: `2026-11-28T${end}Z` });
  const day = { rounds: [], runs: [at("old", "08:00:00", "08:00:05"), at("a", "12:00:00", "12:05:00"), at("b", "12:06:00", "12:06:01")] };
  assert.deepEqual(replayRuns(day).runs.map((item) => item.thinker), ["a", "b"]);
});

test("a repo without a run gets every thinker of the catalogue, with nothing that ran", () => {
  const states = thinkerStates({ thinkers, runs: [], all_snapshots: [], all_pairs: [], board_kinds: {} });
  assert.deepEqual(states.map((state) => state.thinker.id), ["feed.moon", "weigh.rock", "dream.rock"]);
  assert.deepEqual(states[0].dots.map((dot) => dot.status), ["never"], "a repo thinker has its one frame");
  assert.deepEqual(states[1].dots, [], "no snapshot is known yet");
  assert.deepEqual(states[1].produces, [{ kind: "rock.weight", notes: 0 }]);
});

test("a message of the status stream is read, and anything else gives nothing", () => {
  const status = { state: "failed", updated_at: "2026-11-28T23:00:00Z", source: "rebuild", error: "OSError: disk full" };
  const command = { command: "rebuild artemis", started_at: "x", ended_at: null, code: null, problem: null, tail: "" };
  assert.deepEqual(parseLiveMessage(JSON.stringify({ status, command })), { status, command });
  assert.deepEqual(parseLiveMessage(JSON.stringify({ status: { state: "dancing", updated_at: "x" }, command: null })), { status: null, command: null });
  assert.deepEqual(parseLiveMessage("not json"), { status: null, command: null });
});

test("the reason of a stop names the limit that stopped it", () => {
  assert.equal(stopReason("stopped early: token budget of adr.retro reached (5000000)").limit, "token budget of the thinker");
  assert.equal(stopReason("stopped early: anthropic: 7.3004 USD are spent or reserved, the limit is 2.70 USD (90% of 3.00 USD)").limit, "USD limit of anthropic");
  assert.equal(stopReason("stopped early: anthropic: this request could cost up to 0.2575 USD, with 2.5290 USD spent or reserved it would cross the limit of 2.70 USD").limit, "USD limit of anthropic");
  assert.equal(stopReason("anthropic: 4.10 USD are spent or reserved today, this request could cost up to 0.2 USD, the limit per day is 4.00 USD").limit, "USD limit per day of anthropic");
  assert.equal(stopReason("models are switched off (CHECKY_LLM_MODE=off)").limit, "models are switched off");
  assert.equal(stopReason("stopped: timed out after 30 min, the time limit of metric.change").limit, "time limit of the thinker");
  assert.equal(stopReason("KeyError: 'churn'"), null, "a bug is no limit");
  assert.equal(stopReason(null), null);
  const tall = layoutPipeline(thinkers, sources, new Set(["weigh.rock"]));
  assert.equal(tall.nodes.get("weigh.rock").height - layoutPipeline(thinkers, sources).nodes.get("weigh.rock").height, 40, "a card with a problem gets room for its reason");
});
