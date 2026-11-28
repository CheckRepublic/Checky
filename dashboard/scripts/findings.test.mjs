import assert from "node:assert/strict";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { registerHooks } from "node:module";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";

// The app uses extensionless imports, which Node's TypeScript loader needs resolved.
registerHooks({
  resolve(specifier, context, next) {
    if (context.parentURL?.includes("/src/lib/") && specifier.startsWith("./") && !path.extname(specifier)) {
      return next(new URL(specifier + ".ts", context.parentURL).href, context);
    }
    return next(specifier, context);
  },
});

const { compareFindings, findingsAnalysed, getFindings } = await import("../src/lib/findings.ts");
const { getManifest } = await import("../src/lib/board.ts");

const t0 = { label: "t0", commit: "old", frame: "snap:old" };
const head = { label: "head", commit: "new", frame: "snap:new" };
const kinds = { "finding.candidate": 3, "finding.ranked": 3 };
const oldFinding = { detector: "cycle.file", title: "Cycle", category: "architecture", analysis_status: "analysed" };
const lackOfScan = { detector: "scanner", title: "Scan unavailable", category: "security", analysis_status: "not_analysed" };
const oldFull = { detector: "duplicates", title: "Duplicate", category: "change_risk", analysis_status: "analysed" };

async function fixture(t, repo, run) {
  const dir = await mkdtemp(path.join(tmpdir(), "checky-findings-"));
  const previous = process.env.CHECKY_RESULTS_DIR;
  process.env.CHECKY_RESULTS_DIR = dir;
  t.after(async () => {
    if (previous === undefined) delete process.env.CHECKY_RESULTS_DIR;
    else process.env.CHECKY_RESULTS_DIR = previous;
    await rm(dir, { recursive: true, force: true });
  });

  const manifest = { kinds, snapshots: [t0, head], pairs: [{ from: t0.commit, to: head.commit }],
    runs: run ? [{ thinker: "detector.structure", frame_key: head.frame, current: true, status: "done", ...run }] : [] };
  const notes = [
    ["candidate-cycle", "finding.candidate", {}, true],
    ["candidate-scan", "finding.candidate", {}, true],
    ["candidate-dupe", "finding.candidate", oldFull, false],
    ["ranked-cycle", "finding.ranked", { ...oldFinding, rank: 1, finding: "candidate-cycle", finding_key: "cycle.file:a|b" }],
    ["ranked-dupe", "finding.ranked", { rank: 2, finding: "candidate-dupe", finding_key: "duplicates:a|b" }],
    ["ranked-scan", "finding.ranked", { ...lackOfScan, rank: 3, finding: "candidate-scan", finding_key: "scanner:unavailable" }],
  ];
  const root = path.join(dir, repo);
  await mkdir(path.join(root, "notes"), { recursive: true });
  await writeFile(path.join(root, "manifest.json"), JSON.stringify(manifest));
  for (const kind of Object.keys(kinds)) {
    const items = notes.filter((note) => note[1] === kind).map(([id, kind, payload, payload_omitted]) =>
      ({ id, kind, frame: t0.frame, payload, payload_omitted, status: "active", current: true, level: 2 }));
    await writeFile(path.join(root, "notes", kind + ".json"), JSON.stringify({ notes: items }));
  }
}

test("ranked category and analysis status survive an envelope-only candidate", async (t) => {
  await fixture(t, "envelopes", null);
  const { ranked, notAnalysed } = await getFindings("envelopes", "t0");
  assert.deepEqual(ranked.map((finding) => finding.category), ["architecture", "change_risk"]);
  assert.equal(ranked.filter((finding) => finding.category === "architecture").length, 1);
  assert.equal(ranked[0].candidate, null);
  assert.deepEqual(notAnalysed.map((finding) => finding.id), ["ranked-scan"]);
});

test("a completed zero-finding run keeps the gone findings", async (t) => {
  await fixture(t, "resolved", {});
  const manifest = await getManifest("resolved");
  assert.equal(findingsAnalysed(manifest, head), true);
  const comparison = await compareFindings("resolved", "head");
  assert.deepEqual(comparison.fresh, []);
  assert.deepEqual(comparison.gone.map((finding) => finding.id), ["ranked-cycle", "ranked-dupe"]);
});

test("an absent or retired run leaves the snapshot unanalysed", async (t) => {
  for (const [repo, run] of [["absent", null], ["retired", { error: "a required input is gone" }]]) {
    await t.test(repo, async (caseTest) => {
      await fixture(caseTest, repo, run);
      assert.equal(findingsAnalysed(await getManifest(repo), head), false);
      assert.equal(await compareFindings(repo, "head"), null);
    });
  }
});
