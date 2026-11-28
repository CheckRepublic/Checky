// Tests of the pure helpers of the companion (src/lib/checkyLines.ts, src/lib/checkyGuide.ts). Run: pnpm test:checky
import assert from "node:assert/strict";
import { test } from "node:test";

const { LINES, greetingMoment, pickLine, pickOf } = await import("../src/lib/checkyLines.ts");
const { PAGE_LINES, TOUR_ORDER, matchView, nearestSnap, viewOf } = await import("../src/lib/checkyGuide.ts");
const { NAV, navFor } = await import("../src/lib/nav.ts");

// Every value a random source can give that changes the choice, the borders included.
const RANDOMS = [0, 0.01, 0.2, 0.25, 0.34, 0.5, 0.66, 0.75, 0.99, 0.999999];

/** Every line pickLine can give for a moment. */
const reachable = (moment, last, facts) => new Set(RANDOMS.map((value) => pickLine(moment, last, facts, () => value)));

test("pickLine never repeats the last line when there is another one", () => {
  for (const [moment, lines] of Object.entries(LINES)) {
    // the facts that keep every line of the moment in play
    const facts = { repo: "Artemis", repos: 3, stops: 4, left: 1 };
    assert.ok(lines.length > 1, `${moment} has more than one line`);
    for (const line of lines) {
      const last = line.replaceAll("{repo}", "Artemis");
      const next = reachable(moment, last, facts);
      assert.ok(!next.has(last), `${moment}: "${last}" came twice in a row`);
      assert.equal(next.size, lines.length - 1, `${moment}: every other line can follow "${last}"`);
    }
    assert.equal(reachable(moment, null, facts).size, lines.length, `${moment}: every line can come first`);
  }
});

test("a moment with one line left says it again", () => {
  assert.equal(pickLine("tourStart", "Let me show you around.", { stops: 3 }), "Let me show you around.");
  assert.equal(pickOf(["Only."], "Only."), "Only.");
  assert.equal(pickOf([], "Only."), "");
  // a random source that returns 1 must not read past the end
  assert.equal(pickOf(["a", "b"], null, () => 1), "b");
});

test("lines that name a count are left out for other counts", () => {
  const all = (moment) => new Set(LINES[moment]);
  assert.deepEqual(reachable("start", null, { repos: 3 }), all("start"));
  for (const repos of [undefined, 0, 1, 2, 4]) {
    assert.deepEqual(reachable("start", null, { repos }), new Set(["Where to?"]), `start page with ${repos} repositories`);
  }
  assert.deepEqual(reachable("tourStart", null, { stops: 4 }), all("tourStart"));
  for (const stops of [undefined, 1, 2, 3, 5]) {
    assert.deepEqual(reachable("tourStart", null, { stops }), new Set(["Let me show you around."]), `tour with ${stops} stops`);
  }
  assert.deepEqual(reachable("tourNext", null, { left: 1 }), all("tourNext"));
  for (const left of [undefined, 0, 2, 3]) {
    assert.deepEqual(reachable("tourNext", null, { left }), new Set(["Next stop."]), `tour with ${left} stops left`);
  }
});

test("pickLine fills {repo}, and leaves the line out without a name", () => {
  assert.equal(pickLine("open", null, { repo: "Artemis" }, () => 0), "Ask me about Artemis.");
  const named = reachable("open", null, { repo: "Sample B" });
  assert.ok(named.has("Ask me about Sample B."));
  for (const facts of [{}, { repo: "" }]) {
    const lines = reachable("open", null, facts);
    assert.equal(lines.size, LINES.open.length - 1);
    for (const line of lines) assert.ok(!line.includes("{repo}") && !line.startsWith("Ask me about"), line);
  }
  for (const moment of Object.keys(LINES)) {
    for (const line of reachable(moment, null, { repo: "Artemis", repos: 3, stops: 4 })) assert.ok(!line.includes("{"), `${moment}: ${line}`);
  }
});

test("no line holds an em dash", () => {
  for (const line of [...Object.values(LINES).flat(), ...Object.values(PAGE_LINES)]) assert.ok(!line.includes("—"), line);
});

test("greetingMoment changes at 5, 11 and 21 o'clock", () => {
  const expected = { 0: "greetLate", 4: "greetLate", 5: "greetMorning", 10: "greetMorning", 11: "greetDay", 20: "greetDay", 21: "greetLate", 23: "greetLate" };
  for (const [hour, moment] of Object.entries(expected)) assert.equal(greetingMoment(Number(hour)), moment, `${hour} o'clock`);
});

test("viewOf names the repository and the view of every page of the app", () => {
  const cases = {
    "/": [null, "start"],
    "/checky": [null, "other"],
    "/login": [null, "other"],
    "/logout": [null, "other"],
    "/api/sample/checky": [null, "other"],
    "/sample": ["sample", "briefing"],
    "/sample/": ["sample", "briefing"],
    "/sample/findings": ["sample", "findings"],
    "/sample/findings/n_8b2d7df8ba3f538e": ["sample", "finding"],
    "/sample/drift": ["sample", "drift"],
    "/sample/map": ["sample", "map"],
    "/sample/map/exam": ["sample", "module"],
    "/sample/adrs": ["sample", "adrs"],
    "/sample/ask": ["sample", "ask"],
    "/sample/topics": ["sample", "topics"],
    "/sample/bonus": ["sample", "bonus"],
    "/sample/runs": ["sample", "runs"],
    "/sample/notes/n_8b2d7df8ba3f538e": ["sample", "note"],
    // pages that do not exist
    "/sample/notes": ["sample", "other"],
    "/sample/nothing": ["sample", "other"],
    "/sample/nothing/below": ["sample", "other"],
    // a repository whose name is a view name, and names the address bar shows encoded
    "/map": ["map", "briefing"],
    "/map/map/map": ["map", "module"],
    "/sample-b/drift": ["sample-b", "drift"],
    "/my%20repo/map/web%2Fapi": ["my repo", "module"],
  };
  for (const [pathname, [repo, view]] of Object.entries(cases)) assert.deepEqual(viewOf(pathname), { repo, view }, pathname);
});

test("every view but 'other' has a line, and every tour stop is a navigation item", () => {
  for (const [view, line] of Object.entries(PAGE_LINES)) assert.equal(line === "", view === "other", view);
  const ids = NAV.map((item) => item.id);
  for (const stop of TOUR_ORDER) assert.ok(ids.includes(stop), stop);
});

// The navigation of a repo with data for every view, and of one that has only findings.
const everyKind = Object.fromEntries(NAV.flatMap((item) => item.requires ?? []).map((kind) => [kind, 1]));
const full = navFor("sample", everyKind);
const small = navFor("sample", { "finding.ranked": 3 });
const idOf = (text, links = full) => matchView(text, links)?.id ?? null;

test("matchView finds a view by its name, with and without 'go to'", () => {
  const cases = {
    drift: "drift",
    "Drift": "drift",
    "  DRIFT  ": "drift",
    "drift?": "drift",
    "Go to Drift.": "drift",
    "go to the drift page": "drift",
    "switch to drift": "drift",
    "the changes": "drift",
    map: "map",
    "show me the map": "map",
    "show map": "map",
    "please go to the map": "map",
    "navigate to the map view": "map",
    "bring me to the module map": "map",
    findings: "findings",
    "take me to findings": "findings",
    "jump to findings": "findings",
    "findings tab": "findings",
    decisions: "adrs",
    "open decisions": "adrs",
    "go to adrs": "adrs",
    "Decisions!": "adrs",
    briefing: "briefing",
    "go to the briefing": "briefing",
    home: "briefing",
    ask: "ask",
    "open ask": "ask",
    topics: "topics",
    "go to topics": "topics",
    bonus: "bonus",
    "Before/after March 2025": "bonus",
    "show me the before/after march 2025 page": "bonus",
    runs: "runs",
    "Runs and cost": "runs",
    "go to runs and cost": "runs",
  };
  for (const [text, id] of Object.entries(cases)) assert.equal(idOf(text), id, text);
  // the label and the id of every item match, with and without "go to"
  for (const link of full) {
    for (const name of [link.id, link.label]) {
      assert.equal(matchView(name, full), link, name);
      assert.equal(matchView(`go to ${name}`, full), link, `go to ${name}`);
      assert.equal(matchView(`Go to the ${name} page`, full), link, `Go to the ${name} page`);
    }
  }
});

test("matchView leaves questions alone", () => {
  const questions = [
    "why did the drift grow?",
    "what is drift?",
    "explain drift",
    "is drift bad",
    "show drift changes",
    "what is the map?",
    "show me the drift of the exam module",
    "how many findings are there?",
    "what should I fix first?",
    "which decisions were derived from the history?",
    "who owns the billing module?",
    "what needs me today?",
    "go to",
    "open",
    "show me around",
    "",
    "   ",
    "?",
  ];
  for (const text of questions) assert.equal(idOf(text), null, JSON.stringify(text));
});

test("matchView finds only views the repository has", () => {
  assert.deepEqual(small.map((link) => link.id), ["briefing", "findings", "ask", "runs"]);
  assert.equal(idOf("findings", small), "findings");
  assert.equal(idOf("go to drift", small), null);
  assert.equal(idOf("map", small), null);
  assert.equal(idOf("decisions", small), null);
  // without a briefing the start page of the repo is called "Overview"
  assert.equal(small[0].label, "Overview");
  assert.equal(idOf("overview", small), "briefing");
  assert.equal(idOf("go to the briefing", small), "briefing");
});

test("nearestSnap gives the nearest point within reach", () => {
  const points = [
    { x: 0, y: 0, item: "dock" },
    { x: 100, y: 0, item: "perch" },
    { x: 100, y: 100, item: "card" },
  ];
  assert.equal(nearestSnap(90, 10, points, 140)?.item, "perch");
  assert.equal(nearestSnap(10, 10, points, 140)?.item, "dock");
  assert.equal(nearestSnap(100, 80, points, 140)?.item, "card");
  assert.equal(nearestSnap(100, 0, points, 0)?.item, "perch", "a drop on the point itself");
  assert.deepEqual(nearestSnap(90, 10, points, 140), points[1], "the point is returned as it was given");
  // the border of the reach counts as within
  assert.equal(nearestSnap(-140, 0, points, 140)?.item, "dock");
  assert.equal(nearestSnap(-141, 0, points, 140), null);
  assert.equal(nearestSnap(400, 400, points, 140), null);
  assert.equal(nearestSnap(0, 0, [], 140), null);
});
