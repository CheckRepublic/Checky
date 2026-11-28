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
const { SCORE_BANDS, scoreBand } = await import("../src/lib/scoreBand.ts");

test("the score band is a fixed function of the shown score", () => {
  const label = (score) => scoreBand(score)?.label;
  assert.equal(label(1), "Very high");
  assert.equal(label(0.5), "Very high");
  assert.equal(label(0.49), "High");
  assert.equal(label(0.25), "High");
  assert.equal(label(0.249), "High", "0.249 is shown as 0.25");
  assert.equal(label(0.244), "Medium");
  assert.equal(label(0.1), "Medium");
  assert.equal(label(0.094), "Low");
  assert.equal(label(0), "Low");
  assert.equal(scoreBand(Number.NaN), null);
  // highest first, and the last band catches every score down to 0
  assert.deepEqual(SCORE_BANDS.map((band) => band.min), [0.5, 0.25, 0.1, 0]);
});

const t0 = { label: "t0", commit: "old", frame: "snap:old" };
const head = { label: "head", commit: "new", frame: "snap:new" };
const kinds = { "finding.candidate": 3, "finding.ranked": 3 };
const oldFinding = { detector: "cycle.file", title: "Cycle", category: "architecture", analysis_status: "analysed" };
const lackOfScan = { detector: "scanner", title: "Scan unavailable", category: "security", analysis_status: "not_analysed" };
const oldFull = { detector: "duplicates", title: "Duplicate", category: "change_risk", analysis_status: "analysed" };

async function fixture(t, repo, run, moreRuns = []) {
  const dir = await mkdtemp(path.join(tmpdir(), "checky-findings-"));
  const previous = process.env.CHECKY_RESULTS_DIR;
  process.env.CHECKY_RESULTS_DIR = dir;
  t.after(async () => {
    if (previous === undefined) delete process.env.CHECKY_RESULTS_DIR;
    else process.env.CHECKY_RESULTS_DIR = previous;
    await rm(dir, { recursive: true, force: true });
  });

  const manifest = { kinds, snapshots: [t0, head], pairs: [{ from: t0.commit, to: head.commit }],
    runs: [...(run ? [{ thinker: "detector.structure", ...run }] : []), ...moreRuns]
      .map((entry) => ({ frame_key: head.frame, current: true, status: "done", ...entry })) };
  // the last entry is the thinker that wrote the note
  const notes = [
    ["candidate-cycle", "finding.candidate", {}, true, "detector.structure"],
    ["candidate-scan", "finding.candidate", {}, true, "import.scan"],
    ["candidate-dupe", "finding.candidate", oldFull, false, "detector.duplicates"],
    ["ranked-cycle", "finding.ranked", { ...oldFinding, rank: 1, finding: "candidate-cycle", finding_key: "cycle.file:a|b" }],
    ["ranked-dupe", "finding.ranked", { rank: 2, finding: "candidate-dupe", finding_key: "duplicates:a|b" }],
    ["ranked-scan", "finding.ranked", { ...lackOfScan, rank: 3, finding: "candidate-scan", finding_key: "scanner:unavailable" }],
  ];
  const root = path.join(dir, repo);
  await mkdir(path.join(root, "notes"), { recursive: true });
  await writeFile(path.join(root, "manifest.json"), JSON.stringify(manifest));
  for (const kind of Object.keys(kinds)) {
    const items = notes.filter((note) => note[1] === kind).map(([id, kind, payload, payload_omitted, thinker]) =>
      ({ id, kind, frame: t0.frame, payload, payload_omitted, thinker: thinker ?? "rank.score", status: "active", current: true, level: 2 }));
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

test("a finding is gone only when its own detector checked the snapshot", async (t) => {
  // only the structure detector ran at head: the cycle is gone, the duplicate was not looked for
  await fixture(t, "resolved", {});
  const manifest = await getManifest("resolved");
  assert.equal(findingsAnalysed(manifest, head), true);
  const comparison = await compareFindings("resolved", "head");
  assert.deepEqual(comparison.fresh, []);
  assert.deepEqual(comparison.gone.map((finding) => finding.id), ["ranked-cycle"]);
});

test("the findings of every detector that finished at head are gone", async (t) => {
  await fixture(t, "both", {}, [{ thinker: "detector.duplicates" }]);
  const comparison = await compareFindings("both", "head");
  assert.deepEqual(comparison.gone.map((finding) => finding.id), ["ranked-cycle", "ranked-dupe"]);
});

test("a detector run that refused a note says nothing about absence", async (t) => {
  await fixture(t, "refused", { rejected: 1 }, [{ thinker: "detector.duplicates" }]);
  const comparison = await compareFindings("refused", "head");
  assert.deepEqual(comparison.gone.map((finding) => finding.id), ["ranked-dupe"]);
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

test("a rule at its cap at head hides the absence of its violations, also without the payload of the earlier one", async (t) => {
  // docs/adr/0246: detector.rules writes at most the cap per rule; the rule id comes from the finding key
  const dir = await mkdtemp(path.join(tmpdir(), "checky-rules-"));
  const previous = process.env.CHECKY_RESULTS_DIR;
  process.env.CHECKY_RESULTS_DIR = dir;
  t.after(async () => {
    if (previous === undefined) delete process.env.CHECKY_RESULTS_DIR;
    else process.env.CHECKY_RESULTS_DIR = previous;
    await rm(dir, { recursive: true, force: true });
  });
  const violation = (rule, pair) => ({ detector: "rule_violation", title: `${rule} ${pair}`, category: "architecture",
    analysis_status: "analysed", finding_key: `rule_violation:${rule}|${pair}` });
  const manifest = { kinds: { "finding.candidate": 5, "finding.ranked": 5 }, snapshots: [t0, head],
    pairs: [{ from: t0.commit, to: head.commit }],
    limits: { max_candidates_per_detector: 2, by_frame: { [head.frame]: { rule_violation: 2 }, [t0.frame]: { rule_violation: 2 } } },
    runs: [{ thinker: "detector.rules", frame_key: head.frame, current: true, status: "done" }] };
  const notes = [
    ["c-old-r1", "finding.candidate", {}, true, "detector.rules", t0.frame],
    ["c-old-r2", "finding.candidate", {}, true, "detector.rules", t0.frame],
    ["c-r1-x", "finding.candidate", {}, true, "detector.rules", head.frame],
    ["c-r1-y", "finding.candidate", {}, true, "detector.rules", head.frame],
    ["c-r2-z", "finding.candidate", {}, true, "detector.rules", head.frame],
    ["old-r1", "finding.ranked", { ...violation("r1", "a|b"), rank: 21, finding: "c-old-r1" }, false, null, t0.frame],
    ["old-r2", "finding.ranked", { ...violation("r2", "a|b"), rank: 22, finding: "c-old-r2" }, false, null, t0.frame],
    ["r1-x", "finding.ranked", { ...violation("r1", "c|d"), rank: 1, finding: "c-r1-x" }, false, null, head.frame],
    ["r1-y", "finding.ranked", { ...violation("r1", "e|f"), rank: 2, finding: "c-r1-y" }, false, null, head.frame],
    ["r2-z", "finding.ranked", { ...violation("r2", "g|h"), rank: 3, finding: "c-r2-z" }, false, null, head.frame],
  ];
  const root = path.join(dir, "rules");
  await mkdir(path.join(root, "notes"), { recursive: true });
  await writeFile(path.join(root, "manifest.json"), JSON.stringify(manifest));
  for (const kind of ["finding.candidate", "finding.ranked"]) {
    const items = notes.filter((note) => note[1] === kind).map(([id, kind, payload, payload_omitted, thinker, frame]) =>
      ({ id, kind, frame, payload, payload_omitted, thinker: thinker ?? "rank.score", status: "active", current: true, level: 2 }));
    await writeFile(path.join(root, "notes", kind + ".json"), JSON.stringify({ notes: items }));
  }
  const comparison = await compareFindings("rules", "head");
  // r1 is at its cap at head, so its earlier violation may have been dropped; r2 is below its cap, so it is gone
  assert.deepEqual(comparison.gone.map((finding) => finding.id), ["old-r2"]);
});
