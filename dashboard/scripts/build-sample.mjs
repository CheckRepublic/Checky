// Writes the sample export under sample-results/sample/.
// The layout is the one of `checky run`: manifest.json, notes/<kind>.json, relations.json, attachments/<id>.json.
// The output depends on this file only: a fixed seed, sorted lists, no clock. Run: node scripts/build-sample.mjs

import { createHash } from "node:crypto";
import { mkdirSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const OUT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../sample-results/sample");

const REPO = "sample";
const GITHUB = "example/sample";
const RECORDED = "2026-11-28T01:10:00Z";
const T0 = { label: "t0", commit: "9b8c7d6e5f4a3b2c1d0e9f8a7b6c5d4e3f2a1b0c", date: "2025-03-01T09:00:00Z", frame: "snap:9b8c7d6e5f4a" };
const HEAD = { label: "head", commit: "4f2a9c1e7b3d5a6088c1d2e3f4a5b6c7d8e9f0a1", date: "2026-11-20T16:42:10Z", frame: "snap:4f2a9c1e7b3d" };
const PAIR = { label: "t0..head", frame: "pair:9b8c7d6e5f4a..4f2a9c1e7b3d" };

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const noteId = (key) => `n_${createHash("sha1").update(key).digest("hex").slice(0, 16)}`;
const round = (value, digits = 2) => Number(value.toFixed(digits));
const blobUrl = (commit, file, start, end) =>
  `https://github.com/${GITHUB}/blob/${commit}/${file}#L${start}${end && end !== start ? `-L${end}` : ""}`;

const notes = [];
const relations = [];
const attachments = new Map();

function note(kind, key, fields) {
  const item = {
    id: noteId(`${kind}|${key}`),
    kind,
    schema_version: 1,
    level: fields.level,
    summary: fields.summary,
    subject: fields.subject,
    time_model: fields.time_model ?? "state",
    valid_from: fields.valid_from ?? HEAD.date,
    valid_to: null,
    recorded_at: RECORDED,
    status: fields.status ?? "active",
    confidence: fields.confidence ?? 1.0,
    payload: fields.payload,
    locator: fields.locator ?? null,
    frame: fields.frame,
    finding_key: fields.finding_key ?? null,
    thinker: fields.thinker,
    has_attachment: fields.has_attachment ?? false,
  };
  if (fields.omitted_sources) item.omitted_sources = fields.omitted_sources;
  notes.push(item);
  return item;
}

function relate(from, to, type, selector = "", confidence = null) {
  relations.push({ from: from.id, to: to.id, type, selector, confidence });
}

const subject = (type, ref) => ({ type, ref });
const modules = (...names) => names.map((name) => subject("module", name));

// ---------------------------------------------------------------------------
// Modules and files
// ---------------------------------------------------------------------------

const SERVER_SUFFIXES = ["Service", "Repository", "Resource", "Dto", "Mapper", "Validator", "Config", "Scheduler", "Event", "Listener", "Factory", "Policy", "ExportService", "ImportService", "Settings", "Cache"];
const CLIENT_SUFFIXES = ["service", "component", "detail.component", "list.component", "model", "routes", "store", "resolver", "pipe", "form.component", "dialog.component", "guard"];

const MODULES = [
  { name: "core", group: "server", stem: "Core", files: 34, since: "t0" },
  { name: "account", group: "server", stem: "Account", files: 18, since: "t0" },
  { name: "course", group: "server", stem: "Course", files: 27, since: "t0" },
  { name: "lecture", group: "server", stem: "Lecture", files: 22, since: "t0" },
  { name: "exam", group: "server", stem: "Exam", files: 41, since: "t0" },
  { name: "assessment", group: "server", stem: "Assessment", files: 19, since: "t0" },
  { name: "notification", group: "server", stem: "Notification", files: 11, since: "head" },
  { name: "admin", group: "server", stem: "Admin", files: 13, since: "t0" },
  { name: "client-core", group: "client", stem: "core", files: 24, since: "t0" },
  { name: "client-shared", group: "client", stem: "shared", files: 21, since: "t0" },
  { name: "client-course", group: "client", stem: "course", files: 17, since: "t0" },
  { name: "client-lecture", group: "client", stem: "lecture", files: 14, since: "t0" },
  { name: "client-exam", group: "client", stem: "exam", files: 23, since: "t0" },
  { name: "client-admin", group: "client", stem: "admin", files: 8, since: "head" },
];

// Files the findings point at. They come first in their module.
const NAMED = {
  lecture: ["LectureService", "Lecture", "LectureExportService"],
  exam: ["ExamService", "ExamSession", "ExamScheduler", "ExamExportService"],
  admin: ["AdminExamResource"],
  course: ["CourseResource", "CourseService"],
  account: ["AccountService"],
  "client-exam": ["exam.service", "exam-detail.component"],
  "client-lecture": ["lecture.service"],
};

function filesOf(module, count) {
  const server = module.group === "server";
  const named = NAMED[module.name] ?? [];
  const names = [...named];
  const suffixes = server ? SERVER_SUFFIXES : CLIENT_SUFFIXES;
  const prefixes = server ? ["", "Draft", "Archived", "Shared", "Public"] : ["", "draft-", "archive-", "public-"];
  for (const prefix of prefixes) {
    for (const suffix of suffixes) {
      if (names.length >= count) break;
      const name = server ? `${prefix}${module.stem}${suffix}` : `${prefix}${module.stem}.${suffix}`;
      if (!names.includes(name)) names.push(name);
    }
  }
  const folder = server ? `src/main/java/demo/${module.name}` : `src/main/webapp/app/${module.stem}`;
  return names.slice(0, count).map((name) => `${folder}/${name}.${server ? "java" : "ts"}`);
}

// Module edges with the number of file-level references at head and at t0 (0: the edge did not exist).
const EDGES = [
  ["account", "core", 86, 71],
  ["course", "core", 142, 118],
  ["course", "account", 31, 24],
  ["lecture", "core", 198, 160],
  ["lecture", "course", 54, 49],
  ["lecture", "exam", 11, 6],
  ["exam", "core", 240, 171],
  ["exam", "course", 67, 52],
  ["exam", "assessment", 22, 15],
  ["exam", "lecture", 3, 0],
  ["assessment", "core", 91, 80],
  ["assessment", "course", 18, 18],
  ["notification", "core", 44, 0],
  ["notification", "account", 12, 0],
  ["lecture", "notification", 8, 0],
  ["exam", "notification", 14, 0],
  ["assessment", "notification", 6, 0],
  ["admin", "core", 38, 33],
  ["admin", "account", 27, 21],
  ["admin", "course", 9, 9],
  ["admin", "exam", 4, 0],
  ["client-shared", "client-core", 61, 44],
  ["client-course", "client-core", 77, 70],
  ["client-course", "client-shared", 49, 37],
  ["client-lecture", "client-core", 58, 51],
  ["client-lecture", "client-shared", 36, 30],
  ["client-lecture", "client-course", 21, 19],
  ["client-exam", "client-core", 83, 62],
  ["client-exam", "client-shared", 52, 35],
  ["client-exam", "client-course", 26, 22],
  ["client-exam", "client-lecture", 7, 0],
  ["client-admin", "client-core", 29, 0],
  ["client-admin", "client-shared", 17, 0],
  ["client-admin", "client-course", 6, 0],
];

// File-level references that the code excerpts show. [src file, dst file, line, heuristic]
const PINNED = {
  "lecture->exam": [
    ["src/main/java/demo/lecture/LectureService.java", "src/main/java/demo/exam/ExamService.java", 3, 0],
    ["src/main/java/demo/lecture/LectureService.java", "src/main/java/demo/exam/ExamSession.java", 4, 0],
  ],
  "exam->lecture": [
    ["src/main/java/demo/exam/ExamService.java", "src/main/java/demo/lecture/LectureService.java", 5, 0],
    ["src/main/java/demo/exam/ExamScheduler.java", "src/main/java/demo/lecture/Lecture.java", 7, 0],
    ["src/main/java/demo/exam/ExamExportService.java", "src/main/java/demo/lecture/LectureService.java", 9, 1],
  ],
  "admin->exam": [
    ["src/main/java/demo/admin/AdminExamResource.java", "src/main/java/demo/exam/ExamService.java", 4, 0],
    ["src/main/java/demo/admin/AdminExamResource.java", "src/main/java/demo/exam/ExamSession.java", 5, 0],
  ],
  "course->account": [["src/main/java/demo/course/CourseService.java", "src/main/java/demo/account/AccountService.java", 4, 0]],
  "client-exam->client-lecture": [
    ["src/main/webapp/app/exam/exam-detail.component.ts", "src/main/webapp/app/lecture/lecture.service.ts", 4, 0],
  ],
};

function buildGraph(snapshot, seed) {
  const atHead = snapshot.label === "head";
  const random = mulberry32(seed);
  const present = MODULES.filter((module) => atHead || module.since === "t0").sort((a, b) => a.name.localeCompare(b.name));
  const moduleNames = present.map((module) => module.name);

  const files = [];
  const fileModule = [];
  const perModule = new Map();
  for (const entry of present) {
    const count = atHead ? entry.files : Math.max(4, Math.round(entry.files * 0.78));
    const list = filesOf(entry, count);
    perModule.set(entry.name, list);
    for (const file of list) {
      files.push(file);
      fileModule.push(moduleNames.indexOf(entry.name));
    }
  }
  const order = files.map((file, index) => ({ file, module: fileModule[index] })).sort((a, b) => a.file.localeCompare(b.file));
  const sortedFiles = order.map((entry) => entry.file);
  const sortedModule = order.map((entry) => entry.module);
  const indexOf = new Map(sortedFiles.map((file, index) => [file, index]));

  // A file near the start of its module is used more often than one at the end.
  const pick = (list) => list[Math.min(list.length - 1, Math.floor(Math.pow(random(), 2.2) * list.length))];

  // The resolver of `checky run` writes one row per file pair. A pair that is taken is drawn again
  // from a second stream, so the first stream and every number that comes from it stay as they were.
  const again = mulberry32(seed ^ 0x9e3779b9);
  const taken = new Set();
  const edges = [];
  const add = (from, to, a, b, line, flag) => {
    while (a === b || taken.has(`${a}|${b}`)) {
      a = from[Math.floor(again() * from.length)];
      b = to[Math.floor(again() * to.length)];
    }
    taken.add(`${a}|${b}`);
    edges.push([indexOf.get(a), indexOf.get(b), line, flag]);
  };
  for (const [src, dst, head, t0] of EDGES) {
    const weight = atHead ? head : t0;
    if (weight === 0 || !perModule.has(src) || !perModule.has(dst)) continue;
    const from = perModule.get(src);
    const to = perModule.get(dst);
    const pinned = (PINNED[`${src}->${dst}`] ?? []).filter(([a, b]) => indexOf.has(a) && indexOf.has(b)).slice(0, weight);
    for (const [a, b, line, flag] of pinned) add(from, to, a, b, line, flag);
    for (let i = pinned.length; i < weight; i++) {
      const a = pick(from);
      const b = pick(to);
      add(from, to, a, b, 3 + Math.floor(random() * 38), random() < 0.07 ? 1 : 0);
    }
  }
  // References inside a module. They are part of the attachment and not of the module edges.
  for (const entry of present) {
    const list = perModule.get(entry.name);
    for (let i = 0; i < Math.round(list.length * 1.6); i++) {
      const a = pick(list);
      const b = pick(list);
      if (a !== b) add(list, list, a, b, 3 + Math.floor(random() * 38), 0);
    }
  }
  edges.sort((x, y) => x[0] - y[0] || x[1] - y[1] || x[2] - y[2] || x[3] - y[3]);

  const loc = new Map();
  const complexity = new Map();
  const churn = new Map();
  for (const file of sortedFiles) {
    const lines = 40 + Math.floor(Math.pow(random(), 1.8) * 520);
    loc.set(file, lines);
    complexity.set(file, 2 + Math.floor(lines / 14 + random() * 9));
    churn.set(file, Math.floor(Math.pow(random(), 2.5) * 30));
  }
  const pin = (file, lines, cc, commits) => {
    if (!loc.has(file)) return;
    loc.set(file, lines);
    complexity.set(file, cc);
    churn.set(file, commits);
  };
  pin("src/main/java/demo/exam/ExamService.java", atHead ? 1284 : 760, atHead ? 214 : 121, atHead ? 86 : 41);
  pin("src/main/java/demo/course/CourseResource.java", atHead ? 902 : 811, atHead ? 139 : 128, atHead ? 58 : 63);
  pin("src/main/java/demo/lecture/LectureService.java", 388, 47, atHead ? 29 : 17);
  pin("src/main/webapp/app/exam/exam.service.ts", 271, 33, atHead ? 37 : 12);

  const pairs = new Map();
  for (const [a, b, line, flag] of edges) {
    const src = moduleNames[sortedModule[a]];
    const dst = moduleNames[sortedModule[b]];
    if (src === dst) continue;
    const key = `${src}->${dst}`;
    let entry = pairs.get(key);
    if (!entry) {
      entry = { src, dst, weight: 0, heuristic: 0, samples: [] };
      pairs.set(key, entry);
    }
    entry.weight += 1;
    entry.heuristic += flag;
    entry.samples.push({ src_file: sortedFiles[a], dst_file: sortedFiles[b], line, heuristic: flag === 1 });
  }
  const moduleEdges = [...pairs.values()]
    .sort((x, y) => x.src.localeCompare(y.src) || x.dst.localeCompare(y.dst))
    .map((entry) => {
      const pinnedFirst = PINNED[`${entry.src}->${entry.dst}`] ?? [];
      const isPinned = (sample) => pinnedFirst.some(([a, b, line]) => a === sample.src_file && b === sample.dst_file && line === sample.line);
      const samples = [...entry.samples].sort(
        (x, y) =>
          Number(isPinned(y)) - Number(isPinned(x)) ||
          x.src_file.localeCompare(y.src_file) ||
          x.dst_file.localeCompare(y.dst_file) ||
          x.line - y.line,
      );
      return { src: entry.src, dst: entry.dst, weight: entry.weight, samples: samples.slice(0, 5) };
    });

  const moduleRows = present.map((module) => {
    const list = perModule.get(module.name);
    return { name: module.name, group: module.group, files: list.length, loc: list.reduce((sum, file) => sum + loc.get(file), 0) };
  });
  const heuristic = edges.filter((edge) => edge[3] === 1).length;
  const resolution = {
    resolved: edges.length - heuristic,
    external: Math.round(edges.length * 2.6),
    unresolved: atHead ? 37 : 22,
    heuristic,
    rate: round(edges.length / (edges.length + (atHead ? 37 : 22)), 4),
  };

  return {
    snapshot,
    moduleNames,
    moduleRows,
    moduleEdges,
    perModule,
    files: sortedFiles,
    fileModule: sortedModule,
    edges,
    loc,
    complexity,
    churn,
    resolution,
    crossRefs: moduleEdges.reduce((sum, edge) => sum + edge.weight, 0),
  };
}

/** Modules that are part of a cycle, as sorted lists. */
function cyclesOf(graph) {
  const next = new Map(graph.moduleNames.map((name) => [name, []]));
  for (const edge of graph.moduleEdges) next.get(edge.src).push(edge.dst);
  const reach = (from) => {
    const seen = new Set();
    const stack = [...next.get(from)];
    while (stack.length > 0) {
      const current = stack.pop();
      if (seen.has(current)) continue;
      seen.add(current);
      stack.push(...next.get(current));
    }
    return seen;
  };
  const reached = new Map(graph.moduleNames.map((name) => [name, reach(name)]));
  const done = new Set();
  const cycles = [];
  for (const name of graph.moduleNames) {
    if (done.has(name) || !reached.get(name).has(name)) continue;
    const members = graph.moduleNames.filter((other) => reached.get(name).has(other) && reached.get(other).has(name));
    members.forEach((member) => done.add(member));
    cycles.push(members);
  }
  return cycles;
}

// ---------------------------------------------------------------------------
// E0 and E1: snapshot, commit, graph, churn
// ---------------------------------------------------------------------------

const graphs = { t0: buildGraph(T0, 20250301), head: buildGraph(HEAD, 20261120) };
const graphNotes = {};
const snapshotNotes = {};
const churnNotes = {};

for (const snapshot of [T0, HEAD]) {
  const graph = graphs[snapshot.label];
  const java = graph.files.filter((file) => file.endsWith(".java")).length;
  snapshotNotes[snapshot.label] = note("repo.snapshot", snapshot.label, {
    level: 0,
    summary: `Snapshot ${snapshot.label}: commit ${snapshot.commit.slice(0, 8)} of ${snapshot.date.slice(0, 10)} with ${graph.files.length} source files`,
    subject: [subject("repo", REPO), subject("commit", snapshot.commit)],
    valid_from: snapshot.date,
    payload: {
      label: snapshot.label,
      commit: snapshot.commit,
      date: snapshot.date,
      files: graph.files.length,
      by_language: { java: { files: java, bytes: java * 6100 }, typescript: { files: graph.files.length - java, bytes: (graph.files.length - java) * 3900 } },
      by_role: { production: graph.files.length, test: Math.round(graph.files.length * 0.6) },
    },
    locator: { commit: snapshot.commit, path: null, start: null, end: null, url: `https://github.com/${GITHUB}/tree/${snapshot.commit}` },
    frame: snapshot.frame,
    thinker: "feeder.git",
  });

  const cycles = cyclesOf(graph);
  graphNotes[snapshot.label] = note("code.dependency_graph", snapshot.label, {
    level: 1,
    summary: `Dependency graph of ${snapshot.label}: ${graph.files.length} files, ${graph.edges.length.toLocaleString("en-US")} references, ${graph.moduleRows.length} modules`,
    subject: [subject("repo", REPO)],
    valid_from: snapshot.date,
    payload: { commit: snapshot.commit, modules: graph.moduleRows, module_edges: graph.moduleEdges, resolution: graph.resolution },
    frame: snapshot.frame,
    thinker: "model.dependencies",
    has_attachment: true,
  });
  attachments.set(graphNotes[snapshot.label].id, {
    files: graph.files,
    file_module: graph.fileModule,
    modules: graph.moduleNames,
    edges: graph.edges,
    test_edges: [],
  });
  relate(graphNotes[snapshot.label], snapshotNotes[snapshot.label], "derived_from");
  graph.cycles = cycles;
}

const commitNote = note("git.commit", HEAD.commit, {
  level: 0,
  summary: "Commit 4f2a9c1e: Add exam hook to lecture service",
  subject: [subject("commit", HEAD.commit)],
  time_model: "event",
  payload: {
    sha: HEAD.commit,
    author_name: "Sample Author",
    author_key: "a1b2c3d4e5f6",
    author_date: HEAD.date,
    subject: "Add exam hook to lecture service",
    body: "",
    pr_number: 412,
    trailers: [],
    files: [
      { path: "src/main/java/demo/exam/ExamService.java", added: 31, deleted: 2 },
      { path: "src/main/java/demo/lecture/LectureService.java", added: 10, deleted: 0 },
    ],
    n_files: 2,
    is_merge: false,
  },
  locator: { commit: HEAD.commit, path: null, start: null, end: null, url: `https://github.com/${GITHUB}/commit/${HEAD.commit}` },
  frame: "repo",
  thinker: "feeder.git",
});

for (const snapshot of [T0, HEAD]) {
  const atHead = snapshot.label === "head";
  const from = atHead ? "2025-03-01" : "2023-09-01";
  const commits = atHead ? 4812 : 3105;
  churnNotes[snapshot.label] = note("history.churn", snapshot.label, {
    level: 1,
    summary: `Churn from ${from} to ${snapshot.date.slice(0, 10)}: ${commits.toLocaleString("en-US")} commits changed ${graphs[snapshot.label].files.length - 14} files`,
    subject: [subject("repo", REPO)],
    valid_from: snapshot.date,
    payload: { window_from: from, window_to: snapshot.date.slice(0, 10), commits, files: graphs[snapshot.label].files.length - 14 },
    frame: snapshot.frame,
    thinker: "model.history",
    has_attachment: true,
    omitted_sources: { "git.commit": commits - (atHead ? 1 : 0) },
  });
  if (atHead) relate(churnNotes.head, commitNote, "derived_from");
}

// ---------------------------------------------------------------------------
// E2: metrics
// ---------------------------------------------------------------------------

const metricNotes = { t0: new Map(), head: new Map() };

function metric(snapshot, name, scope, ref, value, extra = {}) {
  const structure = !["module.complexity", "module.churn_12m", "file.complexity", "file.loc", "file.churn_12m", "file.hotspot"].includes(name);
  const source = structure ? graphNotes[snapshot.label] : churnNotes[snapshot.label];
  const short = name.split(".")[1].replace(/_/g, " ");
  const summary =
    scope === "file_table"
      ? `Table ${name} at ${snapshot.label}: one value for each of ${value} production files`
      : `${scope === "module" ? `Module ${ref}` : "Repository"} at ${snapshot.label}: ${short} ${value}${extra.unit ? ` ${extra.unit}` : ""}`;
  const item = note("metric.value", `${snapshot.label}|${name}|${ref}`, {
    level: 2,
    summary,
    subject: [scope === "module" ? subject("module", ref) : subject("repo", REPO)],
    valid_from: snapshot.date,
    payload: { metric: name, scope, value, unit: extra.unit ?? "", details: extra.details ?? {} },
    frame: snapshot.frame,
    thinker: structure ? "metric.structure" : "metric.change",
    has_attachment: scope === "file_table",
  });
  relate(item, source, "derived_from");
  metricNotes[snapshot.label].set(`${name}|${ref}`, item);
  return item;
}

for (const snapshot of [T0, HEAD]) {
  const graph = graphs[snapshot.label];
  const inCycle = new Set(graph.cycles.flat());
  for (const row of graph.moduleRows) {
    const ca = new Set(graph.moduleEdges.filter((edge) => edge.dst === row.name).map((edge) => edge.src)).size;
    const ce = new Set(graph.moduleEdges.filter((edge) => edge.src === row.name).map((edge) => edge.dst)).size;
    const files = graph.perModule.get(row.name);
    metric(snapshot, "module.fan_in", "module", row.name, ca, { unit: "modules" });
    metric(snapshot, "module.fan_out", "module", row.name, ce, { unit: "modules" });
    metric(snapshot, "module.instability", "module", row.name, ca + ce === 0 ? 0 : round(ce / (ca + ce)), { details: { ca, ce } });
    metric(snapshot, "module.loc", "module", row.name, row.loc, { unit: "lines" });
    metric(snapshot, "module.files", "module", row.name, row.files, { unit: "files" });
    metric(snapshot, "module.in_cycle", "module", row.name, inCycle.has(row.name) ? 1 : 0);
    metric(snapshot, "module.complexity", "module", row.name, files.reduce((sum, file) => sum + graph.complexity.get(file), 0));
    metric(snapshot, "module.churn_12m", "module", row.name, files.reduce((sum, file) => sum + graph.churn.get(file), 0), { unit: "commits" });
  }
  metric(snapshot, "repo.modules", "repo", REPO, graph.moduleRows.length, { unit: "modules" });
  metric(snapshot, "repo.module_edges", "repo", REPO, graph.moduleEdges.length, { unit: "edges" });
  metric(snapshot, "repo.cross_module_refs", "repo", REPO, graph.crossRefs, { unit: "references" });
  metric(snapshot, "repo.cycle_count", "repo", REPO, graph.cycles.length, { unit: "cycles" });
  metric(snapshot, "repo.file_cycle_count", "repo", REPO, snapshot.label === "head" ? 4 : 3, { unit: "cycles" });
  metric(snapshot, "repo.resolution_rate", "repo", REPO, graph.resolution.rate);
  metric(snapshot, "repo.files", "repo", REPO, graph.files.length, { unit: "files" });
  metric(snapshot, "repo.loc", "repo", REPO, graph.moduleRows.reduce((sum, module) => sum + module.loc, 0), { unit: "lines" });
  for (const name of ["file.fan_in", "file.reach", "file.complexity", "file.loc", "file.churn_12m", "file.hotspot"]) {
    metric(snapshot, name, "file_table", name, graph.files.length);
  }
}

const headMetric = (name, ref) => metricNotes.head.get(`${name}|${ref}`);
const headValue = (name, ref) => headMetric(name, ref).payload.value;

// ---------------------------------------------------------------------------
// Decisions and drift (kinds of stage 3, so the related notes of a finding can be shown)
// ---------------------------------------------------------------------------

const rule = note("rule", "admin-not-on-exam", {
  level: 0,
  summary: "Rule admin-not-on-exam: the admin module must not depend on the exam module",
  subject: [subject("rule", "admin-not-on-exam")],
  time_model: "decision",
  valid_from: "2024-06-12T00:00:00Z",
  payload: {
    rule_id: "admin-not-on-exam",
    title: "Admin does not depend on exam",
    type: "forbidden_dependency",
    description: "Administration screens read exam data through the course module only.",
    origin: "documented",
    source_path: "docs/architecture/module-rules.md",
    approximation: "Checked on imports. The original text speaks of any use.",
    params: { from: "admin", to: "exam" },
  },
  locator: {
    commit: HEAD.commit,
    path: "docs/architecture/module-rules.md",
    start: 21,
    end: 24,
    url: blobUrl(HEAD.commit, "docs/architecture/module-rules.md", 21, 24),
  },
  frame: "repo",
  thinker: "feeder.rules",
});

const adr = note("adr", "adr-0004", {
  level: 0,
  summary: "ADR 0004: exam reads lecture data through course, not through lecture",
  subject: [subject("adr", "adr-0004")],
  time_model: "decision",
  valid_from: "2024-02-05T00:00:00Z",
  payload: {
    adr_id: "adr-0004",
    title: "Exam reads lecture data through course",
    origin: "documented",
    adr_status: "accepted",
    date: "2024-02-05",
    context: "Exam and lecture are released by two teams.",
    decision: "Exam asks course for lecture data. It does not import lecture.",
    consequences: "Course carries the lecture title in its own model.",
    sources: [],
    path: "docs/adr/0004-exam-reads-lecture-through-course.md",
    model: "",
  },
  locator: {
    commit: HEAD.commit,
    path: "docs/adr/0004-exam-reads-lecture-through-course.md",
    start: 1,
    end: 22,
    url: blobUrl(HEAD.commit, "docs/adr/0004-exam-reads-lecture-through-course.md", 1, 22),
  },
  frame: "repo",
  thinker: "feeder.adr",
});

function driftItem(key, type, title, direction, magnitude, measures, moduleNames, selectors, locations = []) {
  const item = note("drift.item", key, {
    level: 2,
    summary: title,
    subject: moduleNames.length > 0 ? modules(...moduleNames) : [subject("repo", REPO)],
    payload: {
      type,
      title,
      from_commit: T0.commit,
      to_commit: HEAD.commit,
      direction,
      magnitude,
      measures,
      modules: moduleNames,
      graph_selectors: selectors,
      locations,
      changes: [],
    },
    frame: PAIR.frame,
    thinker: "drift.diff",
  });
  relate(item, graphNotes.t0, "derived_from");
  relate(item, graphNotes.head, "derived_from");
  return item;
}

const drift = {
  examLecture: driftItem("new_usage|exam->lecture", "new_usage", "New usage: exam now uses lecture (3 references)", "neutral", 0.21, { src: "exam", dst: "lecture", weight_after: 3 }, ["exam", "lecture"], ["exam->lecture"], [
    { path: "src/main/java/demo/exam/ExamService.java", start: 5, end: 5, role: "new import" },
  ]),
  adminExam: driftItem("new_usage|admin->exam", "new_usage", "New usage: admin now uses exam (4 references)", "neutral", 0.24, { src: "admin", dst: "exam", weight_after: 4 }, ["admin", "exam"], ["admin->exam"], [
    { path: "src/main/java/demo/admin/AdminExamResource.java", start: 4, end: 5, role: "new import" },
  ]),
  clientExamLecture: driftItem("new_usage|client-exam->client-lecture", "new_usage", "New usage: client-exam now uses client-lecture (7 references)", "neutral", 0.3, { src: "client-exam", dst: "client-lecture", weight_after: 7 }, ["client-exam", "client-lecture"], ["client-exam->client-lecture"], [
    { path: "src/main/webapp/app/exam/exam-detail.component.ts", start: 4, end: 4, role: "new import" },
  ]),
  cycle: driftItem("cycle_added|exam+lecture", "cycle_added", "New cycle between exam and lecture", "worse", 0.82, { modules: ["exam", "lecture"] }, ["exam", "lecture"], ["exam->lecture", "lecture->exam"]),
};

const verdict = note("drift.verdict", "new_usage|exam->lecture", {
  level: 3,
  summary: "The new use of lecture in exam goes against ADR 0004",
  subject: modules("exam", "lecture"),
  confidence: 0.74,
  payload: { drift_item: drift.examLecture.id, verdict: "against_goal", confidence: 0.74, basis: [adr.id], against_derived_adr: false, model: "llm-large" },
  frame: PAIR.frame,
  thinker: "classify.drift",
});
relate(verdict, drift.examLecture, "derived_from");
relate(verdict, adr, "evidence");
relate(verdict, adr, "violates");

// ---------------------------------------------------------------------------
// E0 code spans and E2 findings
// ---------------------------------------------------------------------------

const CODE = {
  lectureImports: `package demo.lecture;

import demo.exam.ExamService;
import demo.exam.ExamSession;
import org.springframework.stereotype.Service;

@Service
public class LectureService {

    private final ExamService examService;

    public LectureService(ExamService examService) {
        this.examService = examService;
    }
`,
  examImports: `package demo.exam;

import demo.core.Clock;
import demo.course.CourseService;
import demo.lecture.LectureService;
import demo.notification.NotificationService;
import org.springframework.stereotype.Service;

@Service
public class ExamService {

    private final LectureService lectureService;
`,
  examTitle: `    public ExamSummary summarise(Exam exam) {
        String title = lectureService.findTitle(exam.getLectureId());
        return new ExamSummary(exam.getId(), title, exam.getStart(), exam.getEnd());
    }
`,
  examGrade: `    public Grade gradeSubmission(Submission submission, GradingKey key, boolean late) {
        int points = 0;
        for (Answer answer : submission.getAnswers()) {
            Question question = answer.getQuestion();
            if (question.isBonus() && !key.allowsBonus()) {
                continue;
            }
            if (question.getType() == QuestionType.CHOICE) {
                points += answer.isCorrect() ? question.getPoints() : 0;
            } else if (question.getType() == QuestionType.TEXT) {
                points += key.pointsFor(answer.getReview());
            } else if (question.getType() == QuestionType.CODE && answer.getBuild() != null) {
                points += answer.getBuild().passed() ? question.getPoints() : question.getPoints() / 2;
            }
        }
        if (late && !key.acceptsLate()) {
            points = Math.max(0, points - key.latePenalty());
        }
        return key.gradeFor(points);
    }
`,
  adminExam: `package demo.admin;

import demo.core.Paging;
import demo.exam.ExamService;
import demo.exam.ExamSession;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class AdminExamResource {

    private final ExamService examService;
`,
  courseResource: `    @PutMapping("/courses/{id}")
    public CourseDto update(@PathVariable long id, @RequestBody CourseDto dto, Principal principal) {
        Course course = courseService.find(id);
        if (!accountService.mayEdit(principal, course)) {
            throw new AccessDenied(id);
        }
        if (dto.getStart() != null && dto.getEnd() != null && dto.getStart().isAfter(dto.getEnd())) {
            throw new InvalidPeriod(dto.getStart(), dto.getEnd());
        }
        if (dto.isArchived() && !course.isArchived()) {
            courseService.archive(course);
        } else if (!dto.isArchived() && course.isArchived()) {
            courseService.restore(course);
        }
        return mapper.toDto(courseService.save(course, dto));
    }
`,
  courseImports: `package demo.course;

import demo.account.Account;
import demo.account.AccountService;
import demo.core.Clock;
import org.springframework.stereotype.Service;
`,
  clientExamService: `import { HttpClient } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { ExamSummary } from './exam.model';

@Injectable({ providedIn: 'root' })
export class ExamService {
    constructor(private http: HttpClient) {}

    summary(id: number): Observable<ExamSummary> {
        return this.http.get<ExamSummary>(\`api/exams/\${id}/summary\`);
    }
`,
  examRest: `    @GetMapping("/exams/{id}/summary")
    public ExamSummary summary(@PathVariable long id) {
        return summarise(find(id));
    }
`,
  clientExamDetail: `import { Component, inject } from '@angular/core';

import { CourseService } from '../course/course.service';
import { LectureService } from '../lecture/lecture.service';
import { ExamService } from './exam.service';

@Component({ selector: 'app-exam-detail', templateUrl: './exam-detail.component.html' })
export class ExamDetailComponent {
    private lectures = inject(LectureService);
`,
  exportBlock: `        StringBuilder csv = new StringBuilder();
        csv.append("id;title;start;end;participants\\n");
        for (Row row : rows) {
            csv.append(row.getId()).append(';');
            csv.append(escape(row.getTitle())).append(';');
            csv.append(format(row.getStart())).append(';');
            csv.append(format(row.getEnd())).append(';');
            csv.append(row.getParticipants()).append('\\n');
        }
        return csv.toString().getBytes(StandardCharsets.UTF_8);
`,
};

const spanNotes = new Map();

function span(snapshot, file, start, text, role) {
  const key = `${snapshot.label}|${file}|${start}`;
  const known = spanNotes.get(key);
  if (known) return known;
  const end = start + text.replace(/\n$/, "").split("\n").length - 1;
  const url = blobUrl(snapshot.commit, file, start, end);
  const item = note("code.span", key, {
    level: 0,
    summary: `${file.split("/").at(-1)} lines ${start} to ${end}: ${role}`,
    subject: [subject("file", file)],
    valid_from: snapshot.date,
    payload: { path: file, start, end, text, language: file.endsWith(".java") ? "java" : "typescript", commit: snapshot.commit, url, role },
    locator: { commit: snapshot.commit, path: file, start, end, url },
    frame: snapshot.frame,
    thinker: "evidence.spans",
  });
  spanNotes.set(key, item);
  return item;
}

const J = "src/main/java/demo";
const W = "src/main/webapp/app";

/**
 * Candidates at head. reach, activity and confidence are the factors of the ranking; null means
 * the factor could not be computed and falls back to the default of config/ranking.yaml.
 */
const SEVERITY = {
  rule_violation: 1.0,
  "cycle.module": 0.9,
  hotspot: 0.7,
  hidden_coupling: 0.6,
  hub: 0.5,
  unstable_dependency: 0.5,
  new_usage: 0.5,
  scanner: 0.5,
  oversized_component: 0.4,
  duplicates: 0.4,
  knowledge_island: 0.4,
};

const HEAD_FINDINGS = [
  {
    detector: "rule_violation",
    category: "architecture",
    key: "rule_violation:admin|exam",
    title: "admin depends on exam against the rule admin-not-on-exam",
    summary: "The module admin uses exam at 4 places although the rule admin-not-on-exam forbids it",
    modules: ["admin", "exam"],
    files: [`${J}/admin/AdminExamResource.java`],
    measures: { rule: "admin-not-on-exam", references: 4, files: 1 },
    selectors: ["admin->exam"],
    spans: [[`${J}/admin/AdminExamResource.java`, 1, CODE.adminExam, "import that breaks the rule"]],
    metrics: [["module.fan_out", "admin"]],
    reach: 0.71,
    activity: 0.83,
    confidence: 1.0,
    thinker: "detector.rules",
    violates: rule,
    derived: [drift.adminExam],
  },
  {
    detector: "cycle.module",
    category: "architecture",
    key: "cycle.module:exam|lecture",
    title: "Cycle between lecture and exam",
    summary: "Cycle between the modules lecture and exam over 14 references",
    modules: ["lecture", "exam"],
    files: [`${J}/lecture/LectureService.java`, `${J}/exam/ExamService.java`, `${J}/exam/ExamScheduler.java`, `${J}/exam/ExamExportService.java`],
    measures: { references: 14, modules: 2, weakest_edge: "exam->lecture", weakest_edge_references: 3 },
    selectors: ["lecture->exam", "exam->lecture"],
    spans: [
      [`${J}/lecture/LectureService.java`, 1, CODE.lectureImports, "import that closes the cycle"],
      [`${J}/exam/ExamService.java`, 1, CODE.examImports, "import on the weakest edge of the cycle"],
      [`${J}/exam/ExamService.java`, 52, CODE.examTitle, "call that reads the lecture title"],
    ],
    metrics: [["module.in_cycle", "exam"], ["module.in_cycle", "lecture"], ["repo.cycle_count", REPO]],
    reach: 0.93,
    activity: 0.88,
    confidence: 0.93,
    thinker: "detector.structure",
    derived: [drift.cycle],
  },
  {
    detector: "hotspot",
    category: "change_risk",
    key: `hotspot:${J}/exam/ExamService.java`,
    title: "Hotspot ExamService.java",
    summary: "ExamService.java changed in 86 commits in twelve months and has a complexity of 214",
    modules: ["exam"],
    files: [`${J}/exam/ExamService.java`],
    measures: { commits_12m: 86, complexity: 214, loc: 1284, hotspot: 0.99, churn_percentile: 0.99, complexity_percentile: 1.0 },
    selectors: [],
    spans: [[`${J}/exam/ExamService.java`, 118, CODE.examGrade, "most complex function, complexity 31"]],
    metrics: [["file.hotspot", "file.hotspot"], ["file.churn_12m", "file.churn_12m"], ["file.complexity", "file.complexity"]],
    reach: 0.97,
    activity: 0.99,
    confidence: 1.0,
    thinker: "detector.change",
    details: { top_functions: [{ name: "gradeSubmission", start: 118, end: 137, complexity: 31 }, { name: "schedule", start: 204, end: 251, complexity: 22 }] },
  },
  {
    detector: "hotspot",
    category: "change_risk",
    key: `hotspot:${J}/course/CourseResource.java`,
    title: "Hotspot CourseResource.java",
    summary: "CourseResource.java changed in 58 commits in twelve months and has a complexity of 139",
    modules: ["course"],
    files: [`${J}/course/CourseResource.java`],
    measures: { commits_12m: 58, complexity: 139, loc: 902, hotspot: 0.96, churn_percentile: 0.98, complexity_percentile: 0.98 },
    selectors: [],
    spans: [[`${J}/course/CourseResource.java`, 88, CODE.courseResource, "most complex function, complexity 24"]],
    metrics: [["file.hotspot", "file.hotspot"]],
    reach: 0.64,
    activity: 0.98,
    confidence: 1.0,
    thinker: "detector.change",
    details: { top_functions: [{ name: "update", start: 88, end: 103, complexity: 24 }] },
  },
  {
    detector: "hidden_coupling",
    category: "change_risk",
    key: `hidden_coupling:${J}/exam/ExamService.java|${W}/exam/exam.service.ts`,
    title: "ExamService.java and exam.service.ts change together",
    summary: "ExamService.java and exam.service.ts changed together in 23 commits and have no static reference",
    modules: ["exam", "client-exam"],
    files: [`${J}/exam/ExamService.java`, `${W}/exam/exam.service.ts`],
    measures: { shared_commits: 23, share: 0.62, static_edge: false },
    selectors: [],
    spans: [
      [`${J}/exam/ExamService.java`, 64, CODE.examRest, "server side of the shared changes"],
      [`${W}/exam/exam.service.ts`, 1, CODE.clientExamService, "client side of the shared changes"],
    ],
    metrics: [],
    reach: 0.9,
    activity: 0.95,
    confidence: 0.86,
    thinker: "detector.change",
  },
  {
    detector: "hub",
    category: "architecture",
    key: "hub:course",
    title: "course is a hub",
    summary: "The module course is used by 4 modules and uses 2 modules itself",
    modules: ["course"],
    files: [],
    measures: { fan_in: headValue("module.fan_in", "course"), fan_out: headValue("module.fan_out", "course"), neighbours: ["account", "admin", "assessment", "core", "exam", "lecture"] },
    selectors: ["lecture->course", "exam->course", "assessment->course", "admin->course", "course->core", "course->account"],
    spans: [],
    metrics: [["module.fan_in", "course"], ["module.fan_out", "course"]],
    reach: 0.86,
    activity: 0.77,
    confidence: 0.97,
    thinker: "detector.structure",
  },
  {
    detector: "unstable_dependency",
    category: "architecture",
    key: "unstable_dependency:exam|lecture",
    title: "exam depends on lecture, which is less stable",
    summary: `The module exam (instability ${headValue("module.instability", "exam")}) depends on lecture (instability ${headValue("module.instability", "lecture")})`,
    modules: ["exam", "lecture"],
    files: [`${J}/exam/ExamService.java`],
    measures: {
      instability: headValue("module.instability", "exam"),
      instability_of_dependency: headValue("module.instability", "lecture"),
      unstable_share: 0.2,
      references: 3,
    },
    selectors: ["exam->lecture"],
    spans: [[`${J}/exam/ExamService.java`, 1, CODE.examImports, "import on the weakest edge of the cycle"]],
    metrics: [["module.instability", "exam"], ["module.instability", "lecture"]],
    reach: 0.86,
    activity: 0.6,
    confidence: 0.97,
    thinker: "detector.structure",
  },
  {
    detector: "new_usage",
    category: "architecture",
    key: "new_usage:client-exam|client-lecture",
    title: "client-exam uses client-lecture for the first time",
    summary: "The module client-exam uses client-lecture at 7 places. At t0 there was no such reference",
    modules: ["client-exam", "client-lecture"],
    files: [`${W}/exam/exam-detail.component.ts`],
    measures: { weight_after: 7, weight_before: 0 },
    selectors: ["client-exam->client-lecture"],
    spans: [[`${W}/exam/exam-detail.component.ts`, 1, CODE.clientExamDetail, "first import of client-lecture"]],
    metrics: [],
    reach: 0.48,
    activity: null,
    confidence: 1.0,
    thinker: "detector.usage",
    derived: [drift.clientExamLecture],
  },
  {
    detector: "oversized_component",
    category: "architecture",
    key: "oversized_component:exam",
    title: "exam is much larger than the other modules",
    summary: `The module exam has ${headValue("module.loc", "exam").toLocaleString("en-US")} lines, more than any other module`,
    modules: ["exam"],
    files: [],
    measures: { loc: headValue("module.loc", "exam"), files: headValue("module.files", "exam"), percentile: 1.0, median_loc: 4630 },
    selectors: [],
    spans: [],
    metrics: [["module.loc", "exam"], ["module.files", "exam"]],
    reach: 0.93,
    activity: 0.91,
    confidence: 1.0,
    thinker: "detector.structure",
  },
  {
    detector: "duplicates",
    category: "change_risk",
    key: `duplicates:${J}/exam/ExamExportService.java|${J}/lecture/LectureExportService.java`,
    title: "Same block in LectureExportService.java and ExamExportService.java",
    summary: "10 lines with 184 tokens appear in LectureExportService.java and in ExamExportService.java",
    modules: ["lecture", "exam"],
    files: [`${J}/lecture/LectureExportService.java`, `${J}/exam/ExamExportService.java`],
    measures: { tokens: 184, lines: 10, copies: 2 },
    selectors: [],
    spans: [
      [`${J}/lecture/LectureExportService.java`, 40, CODE.exportBlock, "first copy"],
      [`${J}/exam/ExamExportService.java`, 61, CODE.exportBlock, "second copy"],
    ],
    metrics: [],
    reach: 0.41,
    activity: 0.52,
    confidence: 1.0,
    thinker: "detector.change",
  },
  {
    detector: "knowledge_island",
    category: "change_risk",
    key: `knowledge_island:${J}/exam/ExamService.java`,
    title: "ExamService.java is changed by one person",
    summary: "91% of the changes to ExamService.java in twelve months come from one author",
    modules: ["exam"],
    files: [`${J}/exam/ExamService.java`],
    measures: { top_share: 0.91, authors: 3, commits_12m: 86 },
    selectors: [],
    spans: [],
    metrics: [["file.churn_12m", "file.churn_12m"]],
    reach: 0.97,
    activity: 0.99,
    confidence: 1.0,
    thinker: "detector.change",
  },
  {
    detector: "scanner",
    category: "security",
    key: "scanner:sample",
    title: "No scanner result for this snapshot",
    summary: "Security was not analysed: no scanner result (SARIF) was given for this snapshot",
    modules: [],
    files: [],
    measures: {},
    selectors: [],
    spans: [],
    metrics: [],
    reach: null,
    activity: null,
    confidence: null,
    thinker: "detector.scanner",
    notAnalysed: true,
    details: { reason: "no SARIF file in the configuration" },
  },
];

const T0_FINDINGS = [
  {
    detector: "hotspot",
    category: "change_risk",
    key: `hotspot:${J}/course/CourseResource.java`,
    title: "Hotspot CourseResource.java",
    summary: "CourseResource.java changed in 63 commits in twelve months and has a complexity of 128",
    modules: ["course"],
    files: [`${J}/course/CourseResource.java`],
    measures: { commits_12m: 63, complexity: 128, loc: 811, hotspot: 0.98, churn_percentile: 0.99, complexity_percentile: 0.99 },
    selectors: [],
    spans: [[`${J}/course/CourseResource.java`, 81, CODE.courseResource, "most complex function, complexity 22"]],
    metrics: [],
    reach: 0.66,
    activity: 0.99,
    confidence: 1.0,
    thinker: "detector.change",
  },
  {
    detector: "hub",
    category: "architecture",
    key: "hub:course",
    title: "course is a hub",
    summary: "The module course is used by 4 modules and uses 2 modules itself",
    modules: ["course"],
    files: [],
    measures: { fan_in: 4, fan_out: 2, neighbours: ["account", "admin", "assessment", "core", "exam", "lecture"] },
    selectors: ["lecture->course", "exam->course", "assessment->course", "admin->course", "course->core", "course->account"],
    spans: [],
    metrics: [],
    reach: 0.84,
    activity: 0.8,
    confidence: 0.98,
    thinker: "detector.structure",
  },
  {
    detector: "oversized_component",
    category: "architecture",
    key: "oversized_component:exam",
    title: "exam is much larger than the other modules",
    summary: "The module exam has more lines than any other module",
    modules: ["exam"],
    files: [],
    measures: { files: 32, percentile: 1.0 },
    selectors: [],
    spans: [],
    metrics: [],
    reach: 0.9,
    activity: 0.72,
    confidence: 1.0,
    thinker: "detector.structure",
  },
  {
    detector: "scanner",
    category: "security",
    key: "scanner:sample",
    title: "No scanner result for this snapshot",
    summary: "Security was not analysed: no scanner result (SARIF) was given for this snapshot",
    modules: [],
    files: [],
    measures: {},
    selectors: [],
    spans: [],
    metrics: [],
    reach: null,
    activity: null,
    confidence: null,
    thinker: "detector.scanner",
    notAnalysed: true,
    details: { reason: "no SARIF file in the configuration" },
  },
];

const MISSING_VALUE = 0.5;

function buildFindings(snapshot, list) {
  const scored = list.map((finding) => {
    const severity = SEVERITY[finding.detector];
    const missing = [];
    if (finding.reach === null) missing.push("reach");
    if (finding.activity === null) missing.push("activity");
    if (finding.confidence === null) missing.push("confidence");
    const factors = {
      severity,
      reach: finding.reach ?? MISSING_VALUE,
      activity: finding.activity ?? MISSING_VALUE,
      confidence: finding.confidence ?? MISSING_VALUE,
    };
    const score = round(factors.severity * factors.reach * factors.activity * factors.confidence, 4);
    return { finding, factors, missing, score };
  });
  scored.sort((a, b) => b.score - a.score || b.factors.severity - a.factors.severity || a.finding.key.localeCompare(b.finding.key));

  return scored.map(({ finding, factors, missing, score }, index) => {
    const rank = index + 1;
    const subjects = finding.modules.length > 0 ? modules(...finding.modules) : [subject("repo", REPO)];
    const locations = finding.spans.map(([file, start, text, role]) => ({
      path: file,
      start,
      end: start + text.replace(/\n$/, "").split("\n").length - 1,
      role,
    }));
    const candidate = note("finding.candidate", `${snapshot.label}|${finding.key}`, {
      level: 2,
      summary: finding.summary,
      subject: subjects,
      valid_from: snapshot.date,
      payload: {
        detector: finding.detector,
        category: finding.category,
        title: finding.title,
        measures: finding.measures,
        locations,
        graph_selectors: finding.selectors,
        modules: finding.modules,
        files: finding.files,
        analysis_status: finding.notAnalysed ? "not_analysed" : "analysed",
        details: finding.details ?? {},
      },
      frame: snapshot.frame,
      finding_key: finding.key,
      thinker: finding.thinker,
    });
    if (finding.notAnalysed) {
      relate(candidate, snapshotNotes[snapshot.label], "derived_from");
    } else {
      relate(candidate, finding.detector === "hotspot" || finding.detector === "hidden_coupling" || finding.detector === "knowledge_island" ? churnNotes[snapshot.label] : graphNotes[snapshot.label], "derived_from");
    }
    for (const selector of finding.selectors) relate(candidate, graphNotes[snapshot.label], "evidence", selector);
    for (const [name, ref] of finding.metrics) relate(candidate, metricNotes[snapshot.label].get(`${name}|${ref}`), "derived_from");
    for (const [file, start, text, role] of finding.spans) relate(candidate, span(snapshot, file, start, text, role), "evidence");
    for (const source of finding.derived ?? []) relate(candidate, source, "derived_from");
    if (finding.violates) relate(candidate, finding.violates, "violates");

    const ranked = note("finding.ranked", `${snapshot.label}|${finding.key}`, {
      level: 2,
      summary: `Rank ${rank} of ${scored.length}: ${finding.title}, score ${score.toFixed(2)}`,
      subject: subjects,
      valid_from: snapshot.date,
      confidence: factors.confidence,
      payload: { finding: candidate.id, finding_key: finding.key, detector: finding.detector, title: finding.title, rank, score, factors, missing },
      frame: snapshot.frame,
      finding_key: finding.key,
      thinker: "rank.findings",
    });
    relate(ranked, candidate, "derived_from");
    if (!missing.includes("activity")) relate(ranked, churnNotes[snapshot.label], "derived_from");
    if (!missing.includes("reach")) relate(ranked, metricNotes[snapshot.label].get("file.reach|file.reach"), "derived_from");
    return { ...finding, rank, score, factors, missing, candidate, ranked };
  });
}

const headFindings = buildFindings(HEAD, HEAD_FINDINGS);
const t0Findings = buildFindings(T0, T0_FINDINGS);
const byKey = new Map(headFindings.map((finding) => [finding.key, finding]));
const spanOf = (file, start) => spanNotes.get(`head|${file}|${start}`);

// One relation of the kind the first sample had: the commit that added the edge.
relate(byKey.get("cycle.module:exam|lecture").candidate, commitNote, "relates_to", "", 0.8);
relate(byKey.get("cycle.module:exam|lecture").candidate, adr, "violates");

// ---------------------------------------------------------------------------
// Decision model and LLM: triage and judgment
// ---------------------------------------------------------------------------

const TRIAGE = {
  "rule_violation:admin|exam": [0.97, 0.9, 0.88],
  "cycle.module:exam|lecture": [0.91, 0.84, 0.77],
  [`hotspot:${J}/exam/ExamService.java`]: [0.94, 0.81, 0.8],
  [`hidden_coupling:${J}/exam/ExamService.java|${W}/exam/exam.service.ts`]: [0.58, 0.44, 0.52],
  "hub:course": [0.72, 0.55, 0.61],
  [`hotspot:${J}/course/CourseResource.java`]: [0.88, 0.7, 0.74],
  "unstable_dependency:exam|lecture": [0.49, 0.38, 0.45],
  "oversized_component:exam": [0.8, 0.5, 0.66],
  [`knowledge_island:${J}/exam/ExamService.java`]: [0.83, 0.62, 0.7],
  "new_usage:client-exam|client-lecture": [0.66, 0.4, 0.5],
  [`duplicates:${J}/exam/ExamExportService.java|${J}/lecture/LectureExportService.java`]: [0.9, 0.35, 0.8],
};

const triageNotes = new Map();
for (const finding of headFindings) {
  const values = TRIAGE[finding.key];
  if (!values) continue;
  const [plausible, severityScore, severityConfidence] = values;
  const item = note("finding.triage", `head|${finding.key}`, {
    level: 2,
    summary: `${finding.title}: plausible with probability ${plausible.toFixed(2)}, severity ${severityScore.toFixed(2)}`,
    subject: finding.candidate.subject,
    confidence: plausible,
    payload: { finding: finding.ranked.id, plausible, severity_score: severityScore, severity_confidence: severityConfidence, model: "decision-small" },
    frame: HEAD.frame,
    finding_key: finding.key,
    thinker: "triage.findings",
  });
  relate(item, finding.ranked, "derived_from");
  triageNotes.set(finding.key, item);
}

const JUDGMENTS = [
  {
    key: "rule_violation:admin|exam",
    verdict: "confirmed",
    confidence: "high",
    summary: "The admin resource imports two exam classes. Move the two calls behind the course module.",
    claim: "AdminExamResource imports ExamService and ExamSession directly, which the rule admin-not-on-exam forbids.",
    impact: "Every change of the exam service can break the administration screens, and the two teams must release together.",
    action: "Add the two read calls to the course module and let AdminExamResource use them.",
    evidence: [[`${J}/admin/AdminExamResource.java`, 1, "import demo.exam.ExamService;"]],
    rule: true,
  },
  {
    key: "cycle.module:exam|lecture",
    verdict: "confirmed",
    confidence: "high",
    summary: "The cycle blocks separate releases of exam. Cut the edge from exam to lecture first.",
    claim: "The exam module uses the lecture module at three places, and the call in ExamService only reads the lecture title.",
    impact: "A change in lecture can break exam, so the two modules cannot be released separately.",
    action: "Pass the lecture title into exam as a value and remove the three references.",
    evidence: [
      [`${J}/lecture/LectureService.java`, 1, "import demo.exam.ExamService;"],
      [`${J}/exam/ExamService.java`, 52, "String title = lectureService.findTitle(exam.getLectureId());"],
    ],
    onCandidate: true,
  },
  {
    key: `hotspot:${J}/exam/ExamService.java`,
    verdict: "confirmed",
    confidence: "medium",
    summary: "ExamService mixes grading rules for three question types in one function. Split gradeSubmission by question type.",
    claim: "gradeSubmission decides the points for choice, text and code questions and also applies the late penalty.",
    impact: "A new question type or a new penalty rule changes the same function, so unrelated grading rules can break each other.",
    action: "Move the points of each question type into its own class and keep the late penalty in one place.",
    evidence: [[`${J}/exam/ExamService.java`, 118, "if (question.getType() == QuestionType.CHOICE) {"]],
  },
  {
    key: "oversized_component:exam",
    verdict: "needs_context",
    confidence: "low",
    summary: "The size of exam alone does not show a problem. The module boundaries inside exam are not visible from the measurements.",
    claim: "The module exam is the largest module, but the measurements do not show whether it has separable parts.",
    impact: "If the module keeps growing, more teams will change the same module.",
    action: "Check whether grading and scheduling can become two modules.",
    evidence: [],
  },
  {
    key: `knowledge_island:${J}/exam/ExamService.java`,
    verdict: "disputed",
    confidence: "medium",
    summary: "One author wrote most changes, but the file was reviewed by others. The finding overstates the risk.",
    claim: "The share of one author is 91%, but authorship of commits does not show who knows the file.",
    impact: "If the main author leaves, changes to grading may slow down.",
    action: "Let a second person take the next two changes to ExamService.",
    evidence: [],
  },
];

const judgmentNotes = new Map();
for (const entry of JUDGMENTS) {
  const finding = byKey.get(entry.key);
  const evidence = entry.evidence.map(([file, start, quote]) => ({ note: spanOf(file, start).id, quote }));
  const item = note("judgment", `head|${entry.key}`, {
    level: 3,
    summary: entry.summary,
    subject: finding.candidate.subject,
    confidence: { high: 0.85, medium: 0.6, low: 0.35 }[entry.confidence],
    payload: {
      // The schema allows the id of the ranked note or of the candidate. Both occur here.
      finding: entry.onCandidate ? finding.candidate.id : finding.ranked.id,
      verdict: entry.verdict,
      claim: entry.claim,
      impact: entry.impact,
      action: entry.action,
      confidence: entry.confidence,
      evidence,
      model: "llm-large",
    },
    frame: HEAD.frame,
    finding_key: entry.key,
    thinker: "judge.findings",
  });
  relate(item, finding.ranked, "derived_from");
  if (triageNotes.has(entry.key)) relate(item, triageNotes.get(entry.key), "derived_from");
  for (const [file, start] of entry.evidence) relate(item, spanOf(file, start), "evidence");
  if (entry.rule) relate(item, rule, "evidence");
  judgmentNotes.set(entry.key, item);
}

const topic = note("topic", "coupling-lecture-exam", {
  level: 4,
  summary: "Coupling between lecture and exam",
  subject: modules("lecture", "exam"),
  confidence: 0.8,
  payload: {
    title: "Coupling between lecture and exam",
    description: "The two modules depend on each other. One cycle, one rule violation next to it and their judgments belong to this topic.",
    members: [judgmentNotes.get("cycle.module:exam|lecture").id, judgmentNotes.get("rule_violation:admin|exam").id],
    dimension: "architecture",
    model: "llm-large",
  },
  frame: HEAD.frame,
  thinker: "topic.compose",
});
relate(topic, judgmentNotes.get("cycle.module:exam|lecture"), "derived_from");
relate(topic, judgmentNotes.get("rule_violation:admin|exam"), "derived_from");

// ---------------------------------------------------------------------------
// E4: briefings
// ---------------------------------------------------------------------------

const analysed = headFindings.filter((finding) => !finding.notAnalysed);

function fixFirst(list) {
  return list.map((finding, index) => ({
    rank: index + 1,
    finding: finding.candidate.id,
    ranked: finding.ranked.id,
    judgment: judgmentNotes.get(finding.key)?.id ?? null,
    title: finding.title,
  }));
}

const lights = graphs.head.moduleRows
  .map((module) => {
    const own = analysed.filter((finding) => finding.modules.includes(module.name));
    const best = Math.min(...own.map((finding) => finding.rank), Number.POSITIVE_INFINITY);
    return { module: module.name, light: best <= 3 ? "red" : own.length > 0 ? "amber" : "green", findings: own.length };
  })
  .sort((a, b) => a.module.localeCompare(b.module));

const repoValue = (label, name) => metricNotes[label].get(`${name}|${REPO}`).payload.value;
const trendRow = (name, label, direction) => ({
  metric: name,
  label,
  before: repoValue("t0", name),
  after: repoValue("head", name),
  delta: round(repoValue("head", name) - repoValue("t0", name), 4),
  direction,
  notes: [metricNotes.t0.get(`${name}|${REPO}`).id, metricNotes.head.get(`${name}|${REPO}`).id],
});
const trend = {
  from: "t0",
  to: "head",
  direction: "worse",
  metrics: [
    trendRow("repo.cycle_count", "Module cycles", "worse"),
    trendRow("repo.file_cycle_count", "File cycles", "worse"),
    trendRow("repo.cross_module_refs", "References between modules", "neutral"),
    trendRow("repo.module_edges", "Module edges", "neutral"),
    trendRow("repo.modules", "Modules", "neutral"),
    trendRow("repo.loc", "Lines of code", "neutral"),
    { metric: "findings.ranked", label: "Ranked findings", before: t0Findings.filter((f) => !f.notAnalysed).length, after: analysed.length, delta: analysed.length - t0Findings.filter((f) => !f.notAnalysed).length, direction: "worse" },
  ],
};

const BRIEFINGS = [
  {
    persona: "cto",
    headline: "One rule is broken and a new cycle ties exam to lecture",
    mood: "alarmed",
    list: analysed.slice(0, 5),
  },
  {
    persona: "developer",
    headline: `${analysed.length} findings, ${analysed.filter((finding) => finding.modules.includes("exam")).length} of them touch exam`,
    mood: "attentive",
    list: analysed.slice(0, 10),
  },
  {
    persona: "newcomer",
    headline: "14 modules in two groups, with core and client-core at the bottom",
    mood: "calm",
    list: analysed.filter((finding) => ["hotspot", "knowledge_island"].includes(finding.detector)).slice(0, 3),
  },
  {
    persona: "architect",
    headline: "Two places deviate from written decisions",
    mood: "alarmed",
    list: [
      ...analysed.filter((finding) => finding.detector === "rule_violation"),
      ...analysed.filter((finding) => finding.category === "architecture" && finding.detector !== "rule_violation"),
    ].slice(0, 10),
  },
];

for (const briefing of BRIEFINGS) {
  const entries = fixFirst(briefing.list);
  const item = note("briefing", `head|${briefing.persona}`, {
    level: 4,
    summary: `Briefing for ${briefing.persona} at head: ${briefing.headline}`,
    subject: [subject("persona", briefing.persona), subject("repo", REPO)],
    payload: {
      persona: briefing.persona,
      snapshot: "head",
      headline: briefing.headline,
      mood: briefing.mood,
      fix_first: entries,
      module_lights: briefing.persona === "cto" ? lights : [],
      trend: briefing.persona === "cto" ? trend : {},
      // A view spec. Another part of the dashboard renders it.
      view: { title: briefing.headline, blocks: [{ component: "FindingList", notes: entries.map((entry) => entry.ranked) }] },
    },
    frame: HEAD.frame,
    thinker: "briefing.compose",
  });
  for (const finding of briefing.list) {
    relate(item, finding.ranked, "derived_from");
    const judgment = judgmentNotes.get(finding.key);
    if (judgment) relate(item, judgment, "derived_from");
  }
}

// ---------------------------------------------------------------------------
// Manifest
// ---------------------------------------------------------------------------

const TYPES = {
  "feeder.git": "feeder",
  "feeder.rules": "feeder",
  "feeder.adr": "feeder",
  "triage.findings": "decision_model",
  "judge.findings": "llm",
  "classify.drift": "llm",
  "topic.compose": "llm",
};
const MODEL = { decision_model: "decision-small", llm: "llm-large" };
const TOKENS = {
  "triage.findings": [4532, 11, 0.0044],
  "judge.findings": [15900, 1320, 0.0675],
  "classify.drift": [2210, 140, 0.0087],
  "topic.compose": [1420, 96, 0.0057],
};
const FRAME_LABEL = { repo: "repo", [T0.frame]: "t0", [HEAD.frame]: "head", [PAIR.frame]: "t0..head" };

const runKeys = new Map();
for (const item of notes) {
  const key = `${item.thinker}|${item.frame}`;
  runKeys.set(key, (runKeys.get(key) ?? 0) + 1);
}
const runs = [...runKeys.entries()]
  .sort(([a], [b]) => a.localeCompare(b))
  .map(([key, count]) => {
    const [thinker, frame] = key.split("|");
    const type = TYPES[thinker] ?? "deterministic";
    const [input, output, cost] = TOKENS[thinker] ?? [0, 0, 0];
    return {
      thinker,
      version: "1",
      type,
      frame: FRAME_LABEL[frame],
      frame_key: frame,
      status: "done",
      input_tokens: input,
      output_tokens: output,
      cost_usd: cost,
      model: MODEL[type] ?? null,
      notes: count,
      rejected: 0,
      rejections: [],
      error: null,
      current: true,
    };
  });
// A run the write gate refused, replaced by the current run of the same thinker.
runs.push({
  thinker: "judge.findings",
  version: "1",
  type: "llm",
  frame: "head",
  frame_key: HEAD.frame,
  status: "done",
  input_tokens: 2950,
  output_tokens: 240,
  cost_usd: 0.0124,
  model: "llm-large",
  notes: 0,
  rejected: 1,
  rejections: [{ what: "note", reason: "quote not found in the cited note", kind: "judgment", summary: "" }],
  error: null,
  current: false,
});

const usage = { input_tokens: 0, output_tokens: 0, cost_usd: 0, by_thinker: {}, by_model: {} };
for (const run of runs) {
  usage.input_tokens += run.input_tokens;
  usage.output_tokens += run.output_tokens;
  usage.cost_usd = round(usage.cost_usd + run.cost_usd, 6);
  const buckets = [[usage.by_thinker, run.thinker]];
  if (run.model && run.input_tokens + run.output_tokens > 0) buckets.push([usage.by_model, run.model]);
  for (const [bucket, key] of buckets) {
    const slice = (bucket[key] ??= { runs: 0, input_tokens: 0, output_tokens: 0, cost_usd: 0 });
    slice.runs += 1;
    slice.input_tokens += run.input_tokens;
    slice.output_tokens += run.output_tokens;
    slice.cost_usd = round(slice.cost_usd + run.cost_usd, 6);
  }
}

const kinds = {};
for (const item of notes) kinds[item.kind] = (kinds[item.kind] ?? 0) + 1;
const sortKeys = (object) => Object.fromEntries(Object.entries(object).sort(([a], [b]) => a.localeCompare(b)));

// The yardstick of the Runs page, as src/checky/export.py writes it: the source at head, and the catalogue.
const headSource = (payload) => {
  const languages = Object.fromEntries(Object.entries(payload.by_language).sort(([a], [b]) => a.localeCompare(b)).map(([language, stats]) => [language, { files: stats.files, bytes: stats.bytes }]));
  const bytes = Object.values(languages).reduce((sum, stats) => sum + stats.bytes, 0);
  const files = Object.values(languages).reduce((sum, stats) => sum + stats.files, 0);
  return { label: payload.label, commit: payload.commit, files, bytes, tokens_estimate: Math.floor(bytes / 4), languages };
};
const MODEL_USE = {
  "triage.findings": "Answers two typed questions per top finding: is it a plausible problem, and how severe. That takes judgment, and the answer never moves the rank.",
  "judge.findings": "Reads the code and history behind each top finding and writes a judgment that quotes them. Whether a finding is a real problem cannot be counted, it takes reading the code.",
  "classify.drift": "Answers yes or no per large difference between two snapshots: did a merged change intend it, or go against a stated goal? That depends on what the texts mean, so a rule cannot decide it.",
  "topic.compose": "Groups the judgments of a snapshot under a few named headings. Grouping free text by meaning has no fixed rule.",
  "adr.retro": "Drafts the architecture decision nobody wrote down behind a large restructuring, from the pull requests of that time. What the team wanted is only in those texts, and a rule cannot read them.",
  "answer.agent": "Picks the views that answer a free question, and asks the decision model to route it. A question in plain words has no fixed form for a rule to parse. The numbers shown come from the analysis.",
};
const catalogue = (runs) =>
  [...new Map(runs.map((run) => [run.thinker, run.type])).entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([id, type]) => ({ id, type, model_use: type === "llm" || type === "decision_model" ? MODEL_USE[id] : null }));

const manifest = {
  repo: REPO,
  display_name: "Sample",
  github: GITHUB,
  default_ref: "main",
  cutoff: "2025-03-01",
  generated_at: RECORDED,
  snapshots: [T0, HEAD],
  pairs: [{ label: PAIR.label, from: T0.commit, to: HEAD.commit, frame: PAIR.frame, from_label: "t0", to_label: "head" }],
  kinds: sortKeys(kinds),
  board_kinds: sortKeys({ ...kinds, "git.commit": 7917, "code.symbols": 2, change: 1260 }),
  runs,
  usage: { ...usage, by_thinker: sortKeys(usage.by_thinker), by_model: sortKeys(usage.by_model) },
  head_source: headSource(snapshotNotes.head.payload),
  thinkers: catalogue(runs),
  resolution: { [T0.frame]: graphs.t0.resolution, [HEAD.frame]: graphs.head.resolution },
};

// ---------------------------------------------------------------------------
// Write
// ---------------------------------------------------------------------------

function sorted(value) {
  if (Array.isArray(value)) return value.map(sorted);
  if (value && typeof value === "object") return Object.fromEntries(Object.keys(value).sort().map((key) => [key, sorted(value[key])]));
  return value;
}
const dump = (file, value) => {
  mkdirSync(path.dirname(file), { recursive: true });
  writeFileSync(file, `${JSON.stringify(sorted(value), null, 1)}\n`);
};

const ids = new Set();
for (const item of notes) {
  if (ids.has(item.id)) throw new Error(`duplicate note id for ${item.kind}: ${item.summary}`);
  ids.add(item.id);
}
for (const relation of relations) {
  if (!ids.has(relation.from) || !ids.has(relation.to)) throw new Error("relation without note");
}

rmSync(OUT, { recursive: true, force: true });
const byKind = new Map();
for (const item of [...notes].sort((a, b) => a.id.localeCompare(b.id))) {
  const list = byKind.get(item.kind) ?? [];
  list.push(item);
  byKind.set(item.kind, list);
}
for (const [kind, list] of byKind) dump(path.join(OUT, "notes", `${kind}.json`), { kind, notes: list });

const seen = new Set();
const uniqueRelations = relations.filter((relation) => {
  const key = `${relation.from}|${relation.to}|${relation.type}|${relation.selector}`;
  if (seen.has(key)) return false;
  seen.add(key);
  return true;
});
uniqueRelations.sort((a, b) => a.from.localeCompare(b.from) || a.to.localeCompare(b.to) || a.type.localeCompare(b.type) || a.selector.localeCompare(b.selector));
dump(path.join(OUT, "relations.json"), uniqueRelations);

for (const [id, value] of attachments) {
  mkdirSync(path.join(OUT, "attachments"), { recursive: true });
  writeFileSync(path.join(OUT, "attachments", `${id}.json`), JSON.stringify(value));
}
dump(path.join(OUT, "manifest.json"), manifest);

console.log(`${notes.length} notes, ${uniqueRelations.length} relations, ${attachments.size} attachments -> ${OUT}`);
