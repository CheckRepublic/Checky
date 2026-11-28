// Tests of the pure helpers of the companion (src/lib/checkyLines.ts, checkyGuide.ts, checkyBoxes.ts). Run: pnpm test:checky
import assert from "node:assert/strict";
import { test } from "node:test";

const { LINES, greetingMoment, pickLine, pickOf } = await import("../src/lib/checkyLines.ts");
const { PAGE_LINES, TOUR_ORDER, matchView, nearestSnap, tourLine, tourStops, viewOf } = await import("../src/lib/checkyGuide.ts");
const { boxContext, boxLine, matchTitle, readingOrder } = await import("../src/lib/checkyBoxes.ts");
const { NAV, navFor } = await import("../src/lib/nav.ts");
const { MASCOT_MOODS, restingMood } = await import("../src/lib/mascot.ts");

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

test("the tour goes through the tab bar in its order", () => {
  // the views of the bar: every item of lib/nav.ts but "ask", which is the field of the top bar
  assert.deepEqual([...TOUR_ORDER], NAV.filter((item) => !item.search).map((item) => item.id));
  const lines = [
    { nav: "map", line: "14 modules." },
    { nav: "briefing", line: "Start here." },
  ];
  // the order of the page wins, an id twice or outside the tour is left out, a view without a line gets null
  assert.deepEqual(tourStops(["briefing", "findings", "map", "map", "ask", "nothing"], lines), [
    { nav: "briefing", line: "Start here." },
    { nav: "findings", line: null },
    { nav: "map", line: "14 modules." },
  ]);
  assert.deepEqual(tourStops(["map", "briefing"], lines).map((stop) => stop.nav), ["map", "briefing"]);
  assert.deepEqual(tourStops([], lines), []);
  // the navigation of the sample repository: 7 tabs, no Before/after
  const sample = navFor("sample", { briefing: 1, "finding.ranked": 1, "drift.item": 1, "code.dependency_graph": 1, adr: 1, topic: 1 });
  assert.deepEqual(tourStops(sample.map((link) => link.id), []).map((stop) => stop.nav), ["briefing", "findings", "drift", "map", "adrs", "topics", "runs"]);
});

test("tourLine names the count of each stop, and falls back to the page line without one", () => {
  assert.equal(tourLine("briefing", { count: 6, since: "since Thursday" }), "Start here. 6 merged changes since Thursday.");
  assert.equal(tourLine("briefing", { count: 1, since: "the last 30 days" }), "Start here. 1 merged change in the last 30 days.");
  assert.equal(tourLine("briefing", { count: 5, overview: true }), "The overview. 5 ranked findings, the top of the board below.");
  assert.equal(tourLine("findings", { count: 11 }), "11 findings, one dot each. The further right, the sooner to fix.");
  assert.equal(tourLine("drift", { count: 1 }), "1 thing changed between the two snapshots. Biggest first.");
  assert.equal(tourLine("map", { count: 1400 }), "1,400 modules. An arrow means one uses the other.");
  assert.equal(tourLine("adrs", { count: 2, documented: 1, derived: 1 }), "2 decisions. Some are written down, some I derived from the history.");
  assert.equal(tourLine("adrs", { count: 2, documented: 2, derived: 0 }), "2 decisions. Written down in the repository.");
  assert.equal(tourLine("adrs", { count: 1, documented: 0, derived: 1 }), "1 decision. Derived from the history, none written down.");
  assert.equal(tourLine("topics", { count: 1 }), "1 topic. Judgments that belong together, under one heading.");
  assert.equal(tourLine("bonus", { count: 1902, after: 1416, month: "March 2025" }), "1,902 changes before March 2025, 1,416 after. Same code, two periods.");
  assert.equal(tourLine("bonus", { count: 5, after: null }), "5 changes before the cutoff. Same code, two periods.");
  assert.equal(tourLine("runs", { count: 88 }), "88 runs so far. Here is how much of the code went to a model.");
  for (const nav of TOUR_ORDER) {
    assert.equal(tourLine(nav, { count: null }), PAGE_LINES[nav], `${nav} without a count`);
    assert.equal(tourLine(nav, { count: 0 }), PAGE_LINES[nav], `${nav} with nothing counted`);
    assert.ok(!tourLine(nav, { count: 3, after: 2, documented: 1, derived: 2 }).includes("\u2014"), nav);
  }
});

// The visible lines of real boxes of the sample repository (innerText, one entry per line).
const BOX_TEXT = {
  figures: ["New rule breaks", "0", "1 rule checked", "Merged changes", "6", "usual 5 a day", "The largest change has 212 files.", "New bug reports", "2"],
  ledger: [
    "Is Sample better than in March 2025?",
    "Mixed.",
    "Better on 1 count, worse on 2, unchanged on 1. One of the two changes for the worse was intended, by the decision model's reading.",
    "Source note",
  ],
  structure: ["Structure", "exam and lecture now depend on each other", "exam started to use lecture at 3 places. ›", "watch"],
  largeChange: ["Large change", "#409 moved the export services in one step", "212 files", "#409 changed 212 files in 6 modules. ›", "watch"],
  aiMarker: ["AI marker", "More new pull requests carry an AI marker", "3 of 7 pull requests", "usual 9 of 148", "3 of 7 pull requests opened since Thursday carry a visible AI marker."],
  raise: ["To raise with your team", "Messages to users go through the notification module", "Derived by a model from the changes", "not confirmed", "Open the draft"],
  landed: ["Where the changes landed", "14 modules. Size is lines of code, colour is merged changes since Thursday.", "Merged changes:", "0", "1"],
  modelUse: ["Model use", "how much goes to a model", "11%", "of the tokens it would take to send every source file once", "43,372 tokens sent to a model"],
  planned: ["Was it planned?", "1", "made things worse", "0", "made things better"],
  timeline: ["Timeline", "When the team decided what, by year. Zoom the strip, search and sort the list.", "Show all", "Reviewed", "Reason stated", "none yet", "Guesses", "2024-04", "2024-07"],
  scores: ["All findings by score", "Architecture 6", "Change risk 5", "Each dot is one ranked finding, placed by its score.", "Selected: all 11 findings", "0", "0.1", "0.2"],
  periods: ["The two periods", "before 2025-03-01: 1,902 changes · after: 1,416 changes", "Measure", "Before", "After"],
  thinkers: ["Runs per thinker", "sorted by cost", "Thinker", "Runs", "Notes", "Rejected", "Input tokens", "Output tokens", "Cost", "judge.findings", "2"],
};

test("boxLine says one sentence from the title and the first numbers of a box", () => {
  const cases = [
    ["Key figures", BOX_TEXT.figures, 'This is "Key figures": New rule breaks: 0, 1 rule checked.'],
    ["Is Sample better than in March 2025?", BOX_TEXT.ledger, 'This is "Is Sample better than in March 2025?": Better on 1 count, worse on 2, unchanged on 1.'],
    // the type chip above the title is no label of the number below it
    ["exam and lecture now depend on each other", BOX_TEXT.structure, 'This is "exam and lecture now depend on each other": exam started to use lecture at 3 places.'],
    ["#409 moved the export services in one step", BOX_TEXT.largeChange, 'This is "#409 moved the export services in one step": 212 files.'],
    ["More new pull requests carry an AI marker", BOX_TEXT.aiMarker, 'This is "More new pull requests carry an AI marker": 3 of 7 pull requests, usual 9 of 148.'],
    ["Where the changes landed", BOX_TEXT.landed, 'This is "Where the changes landed": 14 modules. Size is lines of code, colour is merged changes since Thursday.'],
    ["Model use", BOX_TEXT.modelUse, 'This is "Model use": 11% of the tokens it would take to send every source file once.'],
    ["Was it planned?", BOX_TEXT.planned, 'This is "Was it planned?": 1 made things worse.'],
    ["The two periods", BOX_TEXT.periods, 'This is "The two periods": before 2025-03-01: 1,902 changes · after: 1,416 changes.'],
    // no number: the description
    ["To raise with your team", BOX_TEXT.raise, 'This is "To raise with your team": Messages to users go through the notification module.'],
    // the ticks of a time axis and of a score axis are no facts
    ["Timeline", BOX_TEXT.timeline, 'This is "Timeline": When the team decided what, by year.'],
    ["All findings by score", BOX_TEXT.scores, 'This is "All findings by score": Selected: all 11 findings.'],
    // the numbers of a table are further down than he reads
    ["Runs per thinker", BOX_TEXT.thinkers, 'This is "Runs per thinker": sorted by cost.'],
  ];
  for (const [title, lines, line] of cases) assert.equal(boxLine(title, lines), line, title);
});

test("boxLine stays honest and short when a box gives little", () => {
  assert.equal(boxLine("", []), "Right here.");
  assert.equal(boxLine("Empty", ["Empty", "  ", "Details"]), 'This is "Empty".');
  assert.equal(boxLine("", ["Merged changes", "6"]), "Merged changes: 6.");
  // a dash of the page never reaches his line, and a long sentence is cut at a word
  assert.equal(boxLine("Drift", ["Two modules \u2014 exam and lecture \u2014 changed 4 times."]), 'This is "Drift": Two modules, exam and lecture, changed 4 times.');
  const long = boxLine("Long", [`${"word ".repeat(80)}with 1 number`]);
  assert.ok(long.length <= 201 && long.endsWith("…"), long);
  for (const lines of Object.values(BOX_TEXT)) {
    const line = boxLine("A box", lines);
    assert.ok(!line.includes("\u2014") && line.length <= 201, line);
  }
});

test("boxContext gives the agent the title and the lines, at most 600 characters", () => {
  assert.equal(boxContext("Model use", BOX_TEXT.modelUse.slice(0, 3)), "Model use\nhow much goes to a model\n11%");
  const long = boxContext("Many", Array.from({ length: 200 }, (_, at) => `line ${at}`));
  assert.ok(long.length <= 600 && long.startsWith("Many\nline 0\n"), long.slice(0, 40));
});

test("matchTitle finds the box an answer names, by whole words, the longest title first", () => {
  const titles = ["Timeline", "Model use", "The biggest shifts, before and after", "Map", "Runs per thinker", "Runs"];
  assert.equal(matchTitle("Look at the timeline of the decisions.", titles), 0);
  assert.equal(matchTitle("Model use shows 11%.", titles), 1);
  assert.equal(matchTitle("See The Biggest Shifts, before and after on the drift page", titles), 2);
  assert.equal(matchTitle("runs per thinker", titles), 4);
  // short titles and parts of words do not count
  assert.equal(matchTitle("the map", titles), -1);
  assert.equal(matchTitle("timelines", titles), -1);
  assert.equal(matchTitle("", titles), -1);
  assert.equal(matchTitle("Timeline", []), -1);
});

test("readingOrder reads rows top to bottom and each row left to right", () => {
  const boxes = [
    { id: "trend", top: 2045, left: 80 },
    { id: "landed", top: 1457, left: 560 },
    { id: "raise", top: 1457, left: 80 },
    { id: "figures", top: 509, left: 80 },
    // a few pixels lower is the same row
    { id: "tile-2", top: 1050, left: 560 },
    { id: "tile-1", top: 1046, left: 80 },
  ];
  assert.deepEqual(readingOrder(boxes).map((box) => box.id), ["figures", "tile-1", "tile-2", "raise", "landed", "trend"]);
  assert.deepEqual(readingOrder([]), []);
});

test("a strong drawing rests in a calm one that loops, so Checky never stands frozen (docs/adr/0304)", () => {
  assert.equal(restingMood("happy"), "calm");
  assert.equal(restingMood("alarmed"), "attentive");
  assert.equal(restingMood("waving"), "calm");
  assert.equal(restingMood("oops"), "confused");
  // He sleeps in the sleepy drawing; a sleepy place (no data yet) only shows it on arrival.
  assert.equal(restingMood("sleepy"), "sleepy");
  assert.equal(restingMood("sleepy", true), "calm");
  // "walk" shows only while he walks; it is never a mood he stands in.
  for (const mood of MASCOT_MOODS.filter((mood) => mood !== "walk")) {
    const rest = restingMood(mood, true);
    assert.equal(restingMood(rest, true), rest, `${mood} rests in ${rest}, which rests in itself`);
    assert.ok(!["happy", "alarmed", "waving", "oops", "walk"].includes(rest), `${mood} rests in a calm drawing, not ${rest}`);
  }
});
