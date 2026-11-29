// Stand-in for "checky ask" in tests of the ask page. It calls no model and writes no file.
// Use: CHECKY_ASK_CMD="node dashboard/scripts/fake-ask.mjs" (the dashboard appends
//      <repo> <text> --persona <p> --json).
// It prints one JSON object in the shape of the real command. The answer is built from the
// notes of the sample export, so the same question gives the same answer.
// A question that contains "fail" exits with code 3; one that contains "no key" prints an error object;
// one that contains "bad spec" gets an answer whose blocks are broken in every way the renderer must survive.
// With --context=<text> (what the user sees on the page, docs/adr/0300) the callout first says how many
// characters of it came and which box came first, so a test sees it arrive in Checky's chat.
// Failures as on production (docs/adr/0310): a question that contains "rebuild" exits with code 3 and the
// text of a missing board; "outage" does the same and fails the chat mode too; "slow" answers after 60 s,
// later than the chat waits for a full answer.

import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

// "explain <repo> --title=... --text=... --page=... --persona=... [--mode=... --context=...] --json": the line
// about a box (lib/explain.ts).
// It answers after 300 ms, like a fast model. A title that contains "fail" exits with code 1 and no line.
if (process.argv[2] === "explain") {
  const option = (name) => {
    const prefix = `--${name}=`;
    return process.argv.slice(3).find((arg) => arg.startsWith(prefix))?.slice(prefix.length) ?? "";
  };
  const title = option("title");
  const role = option("persona") === "engineer" ? "your module" : "your team";
  await new Promise((resolve) => setTimeout(resolve, 300));
  if (/\bfail\b/i.test(title)) {
    console.log(JSON.stringify({ line: null, model: "fake-explain", seconds: 0.3, cost_usd: 0, error: "planned failure of the test command" }));
    process.exit(1);
  }
  // "--mode=drop" and "--mode=notice" with "--context=<sources>": the deeper answer (docs/adr/0324).
  const sources = option("context").split("\n").filter((entry) => entry.startsWith("["));
  const deep = option("mode") === "drop" || option("mode") === "notice";
  const line = deep
    ? `This is about ${title.toLowerCase()}, and it matters for ${role}. I read ${sources.length} ${sources.length === 1 ? "source" : "sources"} behind it. Open the first one to see more.`
    : `Here you see what ${title.toLowerCase()} means for ${role}. Look at the first lines before you go on.`;
  // "--questions": three questions the reader may ask next (docs/adr/0344).
  const questions = process.argv.includes("--questions") ? [`What stands behind ${title.toLowerCase()}?`, "Which items count here?", "Where should I start?"] : undefined;
  console.log(JSON.stringify({ line, ...(questions ? { questions } : {}), model: "fake-explain", seconds: 0.3, cost_usd: 0 }));
  process.exit(0);
}

// "chat <repo> <question> --context=... --history=... --persona=... --json": the quick answer of the chat
// (lib/quickAnswer.ts). It answers after 400 ms from the page it got. "outage" exits with code 1 and no reply.
if (process.argv[2] === "chat") {
  const [, chatRepo = "", question = "", ...options] = process.argv.slice(2);
  const option = (name) => options.find((arg) => arg.startsWith(`--${name}=`))?.slice(name.length + 3) ?? "";
  await new Promise((resolve) => setTimeout(resolve, 400));
  if (/\boutage\b/i.test(question)) {
    console.log(JSON.stringify({ reply: null, model: "fake-chat", seconds: 0.4, cost_usd: 0, error: "planned failure of the test command" }));
    process.exit(1);
  }
  const lines = option("context").split("\n").map((line) => line.trim()).filter(Boolean);
  const turns = option("history").split("\n").filter(Boolean).length;
  const seen = lines.length > 0 ? `From this page I can see ${lines.length} lines, starting with "${lines[0].slice(0, 60)}".` : "I can't see much of this page.";
  const before = turns > 0 ? ` I remember ${turns} earlier turns of our chat.` : "";
  const reply = `${seen} I can't open the full analysis of ${chatRepo} right now, so I won't guess numbers beyond that.${before}`;
  console.log(JSON.stringify({ reply, model: "fake-chat", seconds: 0.4, cost_usd: 0 }));
  process.exit(0);
}

const [repo = "", text = "", ...rest] = process.argv.slice(2);
const personaAt = rest.indexOf("--persona");
const persona = personaAt >= 0 ? (rest[personaAt + 1] ?? "cto") : "cto";
const contextAt = rest.findIndex((word) => word === "--context" || word.startsWith("--context="));
const context = contextAt < 0 ? "" : rest[contextAt].startsWith("--context=") ? rest[contextAt].slice("--context=".length) : (rest[contextAt + 1] ?? "");
const boxFirst = /^The user asks about the box "([^"]*)"/.exec(context);
const seen = !context
  ? ""
  : `I got ${context.length} characters of the page${boxFirst ? `, the box "${boxFirst[1]}" first` : ""}. `;

if (/\b(rebuild|outage)\b/i.test(text)) {
  console.error(`No completed analysis for ${repo} at /data/boards/${repo}.sqlite. Run checky run for this repository first.`);
  process.exit(3);
}
if (/\bslow\b/i.test(text)) await new Promise((resolve) => setTimeout(resolve, 60_000));

if (/\bfail\b/i.test(text)) {
  console.error("fake-ask: the model gateway refused the request (planned failure of the test command)");
  process.exit(3);
}

const usage = { input_tokens: 2140, output_tokens: 186, cost_usd: 0.0092 };
if (/no key/i.test(text)) {
  console.log(JSON.stringify({ question: null, answer: null, notes: [], relations: [], error: "No model is available: no API key is set and CHECKY_LLM_MODE is not fake.", usage: { input_tokens: 0, output_tokens: 0, cost_usd: 0 } }));
  process.exit(1);
}

const here = path.dirname(fileURLToPath(import.meta.url));
const dir = path.resolve(here, "../sample-results", repo, "notes");
const load = (kind) => {
  try {
    return JSON.parse(readFileSync(path.join(dir, `${kind}.json`), "utf8")).notes;
  } catch {
    return [];
  }
};

const ranked = load("finding.ranked").sort((a, b) => a.payload.rank - b.payload.rank);
const spans = load("code.span");
if (ranked.length === 0) {
  console.log(JSON.stringify({ question: null, answer: null, notes: [], relations: [], error: `The repository ${repo} has no ranked findings to answer from.`, usage }));
  process.exit(1);
}

const id = (key) => `n_${createHash("sha256").update(key).digest("hex").slice(0, 16)}`;
const now = "2026-11-28T09:30:00Z";
const base = { schema_version: 1, valid_to: null, recorded_at: now, status: "active", locator: null, frame: "repo", finding_key: null, has_attachment: false };

const question = {
  ...base,
  id: id(`question:${persona}:${text}`),
  kind: "question",
  level: 0,
  summary: text,
  subject: [{ type: "persona", ref: persona }, { type: "repo", ref: repo }],
  time_model: "event",
  valid_from: now,
  confidence: 1,
  payload: { text, persona, scope: `repo:${repo}`, as_of: now, intent: "question", saved: false },
  thinker: "feeder.questions",
};

// A note that exists only in this output: the page must show it from here, not from the export.
const remark = {
  ...base,
  id: id(`remark:${text}`),
  kind: "judgment",
  level: 3,
  summary: "The first three findings touch the exam module, so one refactoring can close all of them.",
  subject: [{ type: "module", ref: "exam" }],
  time_model: "state",
  valid_from: now,
  confidence: 0.6,
  payload: { finding: ranked[0].id, verdict: "needs_context", claim: "The first three findings touch the exam module.", impact: "", action: "", confidence: "medium", evidence: [], model: "fake" },
  thinker: "answer.agent",
};

const top = ranked.slice(0, 3);
const blocks = [
  { component: "MascotCallout", note: top[0].id, text: `${seen}Start here: ${top[0].payload.title}.` },
  { component: "Text", text: `You asked: "${text}". The ranking has ${ranked.length} findings. The first three are listed below with their scores.`, notes: [top[0].id, remark.id] },
  { component: "FindingList", notes: top.map((note) => note.id) },
  { component: "Chart", mark: "bar", query: { kind: "finding.ranked", frame: "head" }, x: "title", y: "score" },
  { component: "Table", query: { kind: "finding.ranked", frame: "head", limit: 5 }, columns: ["rank", "title", "detector", "score"] },
];
if (spans[0]) blocks.push({ component: "CodeExcerpt", note: spans[0].id });

if (/bad spec/i.test(text)) {
  let nested = { component: "Text", text: "Deepest block." };
  for (let depth = 0; depth < 8; depth++) nested = { component: "Stack", blocks: [nested] };
  blocks.splice(
    0,
    blocks.length,
    null,
    42,
    { component: 7 },
    { component: "Sparkline" },
    { component: "Table" },
    { component: "Table", query: { kind: "../../etc/passwd" }, columns: ["a"] },
    { component: "Table", query: { kind: "no.such.kind" }, columns: ["summary", "does.not.exist"] },
    { component: "Chart", mark: "pie", query: { kind: "finding.ranked" }, x: "title", y: "score" },
    { component: "Chart", mark: "line", query: { kind: "finding.ranked" }, x: "title", y: "title" },
    { component: "Stack", blocks: "not a list" },
    { component: "Tabs", tabs: [] },
    { component: "Tabs", tabs: [{ blocks: [{ component: "Timeline", query: { kind: "finding.ranked" }, at: "no_date_here" }] }] },
    { component: "CodeExcerpt", note: "n_0000000000000000" },
    { component: "CodeExcerpt", note: top[0].id },
    { component: "MascotCallout" },
    { component: "FindingList", notes: "n_1" },
    { component: "GraphFocus" },
    { component: "AdrTimeline", notes: ["n_0000000000000000"] },
    { component: "DiffGraph", pair: "no..pair" },
    { component: "Graph", query: { kind: "finding.ranked", limit: -5 } },
    nested,
  );
}

const answer = {
  ...base,
  id: id(`answer:${persona}:${text}`),
  kind: "answer",
  level: 4,
  summary: `Answer to: ${text}`,
  subject: [{ type: "persona", ref: persona }, { type: "repo", ref: repo }],
  time_model: "state",
  valid_from: now,
  confidence: 0.8,
  payload: { question: question.id, title: `Answer to: ${text}`, blocks, persona, intent: "question", model: "fake" },
  thinker: "answer.agent",
};

const shown = [...top, remark, ...(spans[0] ? [spans[0]] : [])];
console.log(
  JSON.stringify({
    question,
    answer,
    notes: shown,
    relations: [
      { from: answer.id, to: question.id, type: "answers", selector: "", confidence: null },
      ...shown.map((note) => ({ from: answer.id, to: note.id, type: "derived_from", selector: "", confidence: null })),
    ],
    error: null,
    usage,
  }),
);
