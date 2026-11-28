// Writes the org rollup "sample-org" over the sample exports "sample" and "sample-b", and lists it in index.json.
// Run: pnpm sample:org   (from dashboard/, after the two repo samples). The output is deterministic.
// The layout follows the org export contract that src/checky/orgexport.py writes. Counts and findings are read
// through the dashboard's own readers, so the rollup cannot disagree with the repo pages it links to.

import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { registerHooks } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const results = path.resolve(here, "../sample-results");
process.env.CHECKY_RESULTS_DIR = results;

// The app uses extensionless imports, which Node's TypeScript loader needs resolved.
registerHooks({
  resolve(specifier, context, next) {
    if (context.parentURL?.includes("/src/lib/") && specifier.startsWith("./") && !path.extname(specifier)) {
      return next(new URL(specifier + ".ts", context.parentURL).href, context);
    }
    return next(specifier, context);
  },
});

const { detectorCap, getManifest, getNotes } = await import("../src/lib/board.ts");
const { repoTrend } = await import("../src/lib/drift.ts");
const { getFindings } = await import("../src/lib/findings.ts");
const { headSnapshot } = await import("../src/lib/format.ts");

const ORG = { name: "sample-org", display_name: "Sample Org", github: "example" };
const MEMBERS = ["sample", "sample-b"];
const TOP = 20;

const id = (key) => `n_${createHash("sha256").update(key).digest("hex").slice(0, 16)}`;

function sortKeys(value) {
  if (Array.isArray(value)) return value.map(sortKeys);
  if (value && typeof value === "object") return Object.fromEntries(Object.keys(value).sort().map((key) => [key, sortKeys(value[key])]));
  return value;
}

const countBy = (items, key) => {
  const out = {};
  for (const item of items) {
    const value = key(item);
    if (value) out[value] = (out[value] ?? 0) + 1;
  }
  return out;
};

// ---------------------------------------------------------------------------
// The one dependency between the samples: campus (sample-b) uses the exam and course packages of sample.
// Every sample names a file of the sample-b graph and a class of the sample graph at their heads.
// ---------------------------------------------------------------------------

const EDGE_SAMPLES = [
  { file: "src/main/java/campus/exam/repository/ExamRepository.java", line: 4, name: "demo.exam.ArchivedExamDto" },
  { file: "src/main/java/campus/exam/service/ExamSubmissionService.java", line: 6, name: "demo.exam.ArchivedExamService" },
  { file: "src/main/java/campus/exam/service/ExamSubmissionService.java", line: 7, name: "demo.course.CourseService" },
  { file: "src/main/java/campus/grading/service/GradeCalculator.java", line: 5, name: "demo.exam.DraftExamDto" },
];

function graphFiles(repo, frame) {
  const notes = JSON.parse(readFileSync(path.join(results, repo, "notes", "code.dependency_graph.json"), "utf8"));
  const note = (notes.notes ?? notes).find((entry) => entry.frame === frame);
  if (!note) throw new Error(`${repo}: no dependency graph at ${frame}`);
  return new Set(JSON.parse(readFileSync(path.join(results, repo, "attachments", `${note.id}.json`), "utf8")).files);
}

async function repoEntry(name, index) {
  const ref = index.repos.find((repo) => repo.name === name);
  const manifest = await getManifest(name);
  const head = headSnapshot(manifest);
  const findings = await getFindings(name, head);
  const metrics = {};
  for (const note of await getNotes(name, "metric.value")) {
    if (note.payload.scope === "repo" && note.frame === head.frame && typeof note.payload.value === "number") metrics[note.payload.metric] = note.payload.value;
  }
  const trend = (await repoTrend(name)).map((series) => ({
    metric: series.metric,
    points: series.points.map((point) => ({ label: point.label, date: point.date, value: point.value, key: point.key })),
  }));
  const pair = manifest.pairs.at(-1) ?? null;
  const dateOf = (commit) => manifest.all_snapshots.find((snapshot) => snapshot.commit === commit)?.date ?? "";
  // A detector at its cap may have found more than it wrote, so its count is a lower bound.
  const candidates = countBy([...findings.ranked, ...findings.unranked], (finding) => finding.detector);
  const atCap = Object.entries(candidates)
    .filter(([detector, count]) => {
      const cap = detectorCap(manifest, head.frame, detector);
      return cap !== null && count >= cap;
    })
    .map(([detector]) => detector)
    .sort();

  return {
    name,
    display_name: manifest.display_name || ref?.display_name || name,
    github: manifest.github || ref?.github || "",
    source: "file",
    status: "ok",
    error: null,
    source_generated_at: manifest.generated_at,
    head: { label: head.label, commit: head.commit, date: head.date, frame: head.frame },
    findings: {
      ranked: findings.ranked.length,
      not_analysed: findings.notAnalysed.length,
      by_detector: countBy(findings.ranked, (finding) => finding.detector),
      by_category: countBy(findings.ranked, (finding) => finding.category),
      at_cap: atCap,
      ranking_overridden: false,
    },
    top_findings: findings.ranked.slice(0, TOP).map((finding) => ({
      id: finding.id,
      key: finding.key,
      rank: finding.rank,
      score: finding.score ?? 0,
      title: finding.title,
      detector: finding.detector,
      category: finding.category,
      modules: finding.modules,
    })),
    metrics,
    trend,
    drift: pair
      ? {
          pair: pair.label,
          from_date: dateOf(pair.from),
          to_date: dateOf(pair.to),
          totals: manifest.drift_totals?.[pair.frame] ?? {},
          directions: manifest.drift_directions?.[pair.frame] ?? {},
        }
      : null,
    usage: { input_tokens: manifest.usage.input_tokens, output_tokens: manifest.usage.output_tokens, cost_usd: manifest.usage.cost_usd },
    links: { depends_on: 0, used_by: 0 },
  };
}

const indexFile = path.join(results, "index.json");
const index = JSON.parse(readFileSync(indexFile, "utf8"));
const repos = [];
for (const name of MEMBERS) repos.push(await repoEntry(name, index));
const byName = new Map(repos.map((repo) => [repo.name, repo]));

const consumer = byName.get("sample-b");
const provider = byName.get("sample");
const consumerFiles = graphFiles("sample-b", consumer.head.frame);
const providerFiles = graphFiles("sample", provider.head.frame);
for (const sample of EDGE_SAMPLES) {
  if (!consumerFiles.has(sample.file)) throw new Error(`sample-b has no file ${sample.file}`);
  const target = `src/main/java/${sample.name.replace(/\./g, "/")}.java`;
  if (!providerFiles.has(target)) throw new Error(`sample has no file ${target}`);
}
const samples = [...EDGE_SAMPLES].sort((a, b) => a.file.localeCompare(b.file) || a.line - b.line).slice(0, 5);
const edges = [
  {
    src: "sample-b",
    dst: "sample",
    kind: "java_import",
    weight: EDGE_SAMPLES.length,
    files: new Set(EDGE_SAMPLES.map((sample) => sample.file)).size,
    exact: EDGE_SAMPLES.length,
    package: 0,
    test_only: false,
    packages: [...new Set(EDGE_SAMPLES.map((sample) => sample.name.split(".").slice(0, -1).join(".")))].sort(),
    consumer_note: id(`code.boundary:sample-b:${consumer.head.frame}`),
    provider_note: id(`code.boundary:sample:${provider.head.frame}`),
    consumer_commit: consumer.head.commit,
    provider_commit: provider.head.commit,
    samples,
  },
];
for (const edge of edges) {
  byName.get(edge.src).links.depends_on += 1;
  byName.get(edge.dst).links.used_by += 1;
}

const body = {
  org: ORG.name,
  display_name: ORG.display_name,
  github: ORG.github,
  repos,
  totals: {
    repos: repos.length,
    failed: repos.filter((repo) => repo.status !== "ok").length,
    ranked: repos.reduce((sum, repo) => sum + repo.findings.ranked, 0),
    loc: repos.reduce((sum, repo) => sum + (repo.metrics["repo.loc"] ?? 0), 0),
    cost_usd: Number(repos.reduce((sum, repo) => sum + repo.usage.cost_usd, 0).toFixed(6)),
    edges: edges.length,
  },
  graph: {
    nodes: repos.map((repo) => ({ repo: repo.name, loc: repo.metrics["repo.loc"] ?? 0, findings: repo.findings.ranked })),
    edges,
    ambiguous: 0,
    unmatched_declared: 0,
  },
};
const content_hash = createHash("sha256").update(JSON.stringify(sortKeys(body))).digest("hex");
// The newest of the repo exports, so a second run writes the same file and the stamp moves only with the samples.
const generated_at = repos.map((repo) => repo.source_generated_at).sort().at(-1);

mkdirSync(path.join(results, "_orgs"), { recursive: true });
writeFileSync(path.join(results, "_orgs", `${ORG.name}.json`), `${JSON.stringify(sortKeys({ ...body, generated_at, content_hash }), null, 1)}\n`);

const orgs = [...(index.orgs ?? []).filter((org) => org.name !== ORG.name), { ...ORG, repos: [...MEMBERS].sort() }].sort((a, b) => a.name.localeCompare(b.name));
writeFileSync(indexFile, `${JSON.stringify({ ...index, orgs }, null, 2)}\n`);
console.log(`wrote _orgs/${ORG.name}.json: ${repos.length} repos, ${body.totals.ranked} ranked findings, ${edges.length} edge`);
