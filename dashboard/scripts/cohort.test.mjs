// The numbers and the wording of the page "Before/after" (src/lib/cohort.ts).
// Run: node --test scripts/cohort.test.mjs

import assert from "node:assert/strict";
import { registerHooks } from "node:module";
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

const {
  MIN_PERIOD_CHANGES,
  COHORT_MEASURES,
  changeText,
  comparable,
  comparator,
  deltaText,
  groupBars,
  groupSummary,
  headline,
  isLevel,
  monthOf,
  periodMonths,
  periodRibbon,
  periodShifts,
  pickReport,
  riskHeadline,
  shiftSummary,
  sizeShifts,
  valueText,
} = await import("../src/lib/cohort.ts");

// Values taken from results/<repo>/notes/cohort.report.json, cut to what the module reads.
const ARTEMIS = {
  before: {
    changes: 3087,
    changes_per_month: 118.93497863924051,
    median_files_per_change: 4,
    share_multi_module: 0.26303854875283444,
    metrics: { "repo.files": 3497, "repo.loc": 342038, "repo.cross_module_refs": 11259 },
  },
  after: {
    changes: 3204,
    changes_per_month: 152.95146783798248,
    median_files_per_change: 6.0,
    share_multi_module: 0.46722846441947563,
    metrics: { "repo.files": 6672, "repo.loc": 716475, "repo.cross_module_refs": 20515 },
  },
  marked: { n: 124, share: 0.03870162297128589, first_change: "2025-03-24T11:40:16Z", median_files_per_change: 9.0, share_multi_module: 0.5483870967741935, share_hotspot: 0.4838709677419355, rework_share: 0.8303571428571429, rework_eligible: 112 },
  same: { n: 2983, median_files_per_change: 6, share_multi_module: 0.4663090848139457, share_hotspot: 0.3583640630238015, rework_share: 0.7693920335429769, rework_eligible: 2862 },
};

const KAFKA = {
  before: { changes: 4504, changes_per_month: 173.52871518987342, median_files_per_change: 3.0, share_multi_module: 0.25754884547069273, metrics: { "repo.files": 3381 } },
  after: { changes: 3611, changes_per_month: 172.58178247262435, median_files_per_change: 2, share_multi_module: 0.29050124619219053, metrics: { "repo.files": 3857 } },
};

const HADOOP = {
  before: { changes: 1254, changes_per_month: 48.31372310126582, median_files_per_change: 2.0, share_multi_module: 0.18261562998405104, metrics: { "repo.files": 7940 } },
  after: { changes: 837, changes_per_month: 40.040835151190485, median_files_per_change: 2, share_multi_module: 0.11469534050179211, metrics: { "repo.files": 8173 } },
  marked: { n: 137, share: 0.16367980884109917, first_change: "2026-01-09T01:04:03Z" },
};

const CHECKY = {
  before: { changes: 1, changes_per_month: 30.436875, median_files_per_change: 1, share_multi_module: 0.0, metrics: { "repo.files": 0.0, "repo.loc": 0.0 } },
  after: { changes: 43, changes_per_month: 1481.9936305732485, median_files_per_change: 29, share_multi_module: 0.7209302325581395, metrics: { "repo.files": 268 } },
  marked: { n: 12, share: 0.27906976744186046, first_change: "2026-11-28T12:41:35Z", rework_share: null, rework_eligible: 0, median_files_per_change: 22.0 },
};

const byId = (shifts, id) => shifts.find((shift) => shift.id === id);
const noDashes = (text) => assert.doesNotMatch(text, /[\u2013\u2014]/);

test("changeText keeps the outputs of the page's change()", () => {
  assert.equal(changeText(118.93, 152.95), "+29%");
  assert.equal(changeText(48.3, 40.0), "-17%");
  assert.equal(changeText(0, 5), "new");
  assert.equal(changeText(0, 0), "0%");
  assert.equal(changeText(null, 5), "");
  assert.equal(changeText(3, null), "");
});

test("monthOf names the cutoff month", () => {
  assert.equal(monthOf("2025-03-01"), "March 2025");
  assert.equal(monthOf(""), "the cutoff");
});

test("Artemis: changes per month, median files and cross-module share", () => {
  const shifts = periodShifts(ARTEMIS.before, ARTEMIS.after);
  assert.deepEqual(
    shifts.map((shift) => shift.id),
    ["changes_per_month", "median_files_per_change", "share_multi_module"],
  );
  const rate = byId(shifts, "changes_per_month");
  assert.equal(`${valueText(rate, rate.before)} to ${valueText(rate, rate.after)}`, "118.9 to 153.0");
  assert.equal(deltaText(rate), "+29%");
  const median = byId(shifts, "median_files_per_change");
  assert.equal(median.kind, "absolute");
  assert.equal(deltaText(median), "4 to 6");
  const cross = byId(shifts, "share_multi_module");
  assert.equal(cross.kind, "points");
  assert.equal(`${valueText(cross, cross.before)} to ${valueText(cross, cross.after)}`, "26% to 47%");
  assert.equal(deltaText(cross), "+21 points");
  assert.ok(shifts.every((shift) => !isLevel(shift)));

  const { sentence, marker } = headline({ month: "March 2025", shifts, comparable: comparable(ARTEMIS.before, ARTEMIS.after), marked: ARTEMIS.marked });
  assert.match(sentence, /^Since March 2025, /);
  assert.match(sentence, /the median files per change went from 4 to 6/);
  assert.match(sentence, /rose by 21 points \(26% to 47%\)/);
  assert.equal(sentence, "Since March 2025, the share of changes that touch several modules rose by 21 points (26% to 47%), the median files per change went from 4 to 6 and changes per month rose by 29% (118.9 to 153.0).");
  assert.doesNotMatch(sentence, /78%/);
  assert.doesNotMatch(`${sentence} ${marker}`, /caus|doubl|because|led to|due to/i);
  assert.equal(marker, "124 changes carry a visible AI marker, 3.9% of the changes after the cutoff, the first on 2025-03-24. That is a lower bound: many changes made with an AI tool carry no marker.");
  noDashes(sentence);
  noDashes(marker);
});

test("Artemis size at the two snapshots", () => {
  const sizes = sizeShifts(ARTEMIS.before, ARTEMIS.after);
  assert.deepEqual(
    sizes.map((shift) => shift.id),
    ["repo.loc", "repo.files", "repo.cross_module_refs"],
  );
  const loc = byId(sizes, "repo.loc");
  assert.equal(`${valueText(loc, loc.before)} to ${valueText(loc, loc.after)}`, "342,038 to 716,475");
  assert.equal(deltaText(loc), "+109%");
  assert.equal(loc.kind, "relative");
});

test("Kafka: changes per month read as about level", () => {
  const shifts = periodShifts(KAFKA.before, KAFKA.after);
  assert.equal(isLevel(byId(shifts, "changes_per_month")), true);
  const { sentence } = headline({ month: "March 2025", shifts, comparable: comparable(KAFKA.before, KAFKA.after), marked: {} });
  assert.match(sentence, /changes per month stayed about level\.$/);
  assert.doesNotMatch(sentence, /changes per month (rose|fell)/);
});

test("every measure level gives an about-level sentence", () => {
  const before = { changes: 500, changes_per_month: 100, median_files_per_change: 3, share_multi_module: 0.3 };
  const after = { changes: 480, changes_per_month: 102, median_files_per_change: 3, share_multi_module: 0.31 };
  const shifts = periodShifts(before, after);
  assert.ok(shifts.every(isLevel));
  const { sentence } = headline({ month: "March 2025", shifts, comparable: comparable(before, after), marked: {} });
  assert.equal(sentence, "Since March 2025, changes per month, the median files per change and the share of changes that touch several modules stayed about level.");
});

test("Hadoop: falling rate and share, the median level", () => {
  const shifts = periodShifts(HADOOP.before, HADOOP.after);
  assert.equal(deltaText(byId(shifts, "changes_per_month")), "-17%");
  assert.equal(deltaText(byId(shifts, "share_multi_module")), "-7 points");
  assert.equal(isLevel(byId(shifts, "median_files_per_change")), true);
  const { sentence, marker } = headline({ month: "March 2025", shifts, comparable: comparable(HADOOP.before, HADOOP.after), marked: HADOOP.marked });
  assert.match(sentence, /changes per month fell by 17% \(48\.3 to 40\.0\)/);
  assert.match(sentence, /fell by 7 points \(18% to 11%\)/);
  assert.match(sentence, /the median files per change stayed about level/);
  assert.match(marker, /^137 changes carry a visible AI marker, 16% of the changes after the cutoff, the first on 2026-01-09\./);
});

test("thin before period: not comparable, no movement in the headline", () => {
  assert.equal(MIN_PERIOD_CHANGES, 30);
  const check = comparable(CHECKY.before, CHECKY.after);
  assert.equal(check.ok, false);
  assert.match(check.reason, /1 change\b/);
  const { sentence, marker } = headline({ month: "November 2026", shifts: periodShifts(CHECKY.before, CHECKY.after), comparable: check, marked: CHECKY.marked });
  assert.match(sentence, /not compared/);
  assert.doesNotMatch(sentence, /rose|fell|went from|level|%/);
  assert.match(marker, /^12 changes carry a visible AI marker, 28% of the changes after the cutoff, the first on 2026-11-28\./);

  const noFiles = comparable({ ...CHECKY.before, changes: 200 }, CHECKY.after);
  assert.equal(noFiles.ok, false);
  assert.match(noFiles.reason, /no files/);
  assert.equal(comparable(ARTEMIS.before, ARTEMIS.after).ok, true);
  assert.equal(comparable({}, {}).ok, false);
});

test("shares move in points, never in percent", () => {
  const share = { id: "s", label: "S", noun: "s", kind: "points", share: true, before: 0.1, after: 0.2 };
  assert.equal(deltaText(share), "+10 points");
  assert.equal(deltaText({ ...share, before: 0.2, after: 0.19 }), "-1 point");
  assert.equal(isLevel({ ...share, before: 0.2, after: 0.215 }), true);
  assert.equal(isLevel({ ...share, before: 0.2, after: 0.23 }), false);
  // 2% to 4% doubles, but stays under the 2-point level band
  assert.equal(isLevel({ ...share, before: 0.02, after: 0.039 }), true);
});

test("a rate from zero reads as new", () => {
  const rate = { id: "changes_per_month", label: "Changes per month", noun: "changes per month", kind: "relative", share: false, before: 0, after: 12 };
  assert.equal(deltaText(rate), "new");
  assert.equal(isLevel(rate), false);
  assert.equal(isLevel({ ...rate, after: 0 }), true);
  const { sentence } = headline({ month: "March 2025", shifts: [rate], comparable: { ok: true, reason: "" }, marked: {} });
  assert.equal(sentence, "Since March 2025, changes per month rose from zero to 12.0.");
});

test("marker sentence with none, one, or no count", () => {
  const shifts = periodShifts(ARTEMIS.before, ARTEMIS.after);
  const at = (marked) => headline({ month: "March 2025", shifts, comparable: { ok: true, reason: "" }, marked }).marker;
  assert.match(at({ n: 0, share: 0 }), /^No change after the cutoff carries a visible AI marker\. That is a lower bound/);
  assert.match(at({ n: 1, share: 0.001, first_change: "2025-05-01T00:00:00Z" }), /^1 change carries a visible AI marker, 0\.1% of the changes after the cutoff, the first on 2025-05-01\./);
  assert.match(at({}), /does not state/);
});

test("comparator: same period first, then unmarked, else null", () => {
  assert.equal(comparator({ unmarked: { n: 10 }, unmarked_same_period: { n: 5 } })?.id, "unmarked_same_period");
  assert.equal(comparator({ unmarked: { n: 10 }, unmarked_same_period: {} })?.id, "unmarked");
  assert.deepEqual(comparator({ unmarked: { n: 10 } })?.group, { n: 10 });
  assert.equal(comparator({}), null);
});

test("group bars: fixed share scale, median max, small and null groups", () => {
  const groups = [
    { id: "marked", label: "marked", group: CHECKY.marked },
    { id: "same", label: "unmarked, same period", group: ARTEMIS.same },
  ];
  const rows = groupBars(COHORT_MEASURES, groups);
  assert.deepEqual(
    rows.map((row) => row.key),
    ["median_files_per_change", "share_multi_module", "share_hotspot", "rework_share"],
  );
  const median = rows[0];
  assert.equal(median.max, 22);
  assert.equal(median.bars[0].fraction, 1);
  assert.equal(median.bars[0].text, "22");
  assert.equal(median.bars[0].size, "12 changes");
  assert.equal(median.bars[0].small, true);
  assert.equal(median.bars[1].small, false);

  const cross = rows[1];
  assert.equal(cross.max, 1);
  assert.equal(cross.bars[0].value, null);
  assert.equal(cross.bars[0].fraction, null);
  assert.equal(cross.bars[0].text, "not measured");
  assert.ok(Math.abs(cross.bars[1].fraction - 0.4663) < 0.001);
  assert.equal(cross.bars[1].text, "47%");

  const rework = rows[3];
  assert.equal(rework.bars[0].text, "not measured");
  assert.equal(rework.bars[0].size, "0 eligible changes");
  assert.equal(rework.bars[0].small, true);
  assert.equal(rework.bars[1].text, "76.9%");
  assert.equal(rework.bars[1].size, "2,862 eligible changes");

  const none = groupBars(COHORT_MEASURES, [{ id: "x", label: "x", group: {} }]);
  assert.equal(none[0].max, 0);
  assert.equal(none[0].bars[0].size, "group size not stated");
  assert.equal(none[0].bars[0].small, true);
});

test("summaries stay within 200 characters, largest movement first", () => {
  const shifts = periodShifts(ARTEMIS.before, ARTEMIS.after);
  const summary = shiftSummary(shifts);
  assert.ok(summary.length <= 200, summary);
  assert.match(summary, /^Changes that touch several modules 26% to 47%, \+21 points; /);
  assert.match(summary, /Median files per change 4 to 6/);
  assert.match(shiftSummary(periodShifts(KAFKA.before, KAFKA.after)), /Changes per month 173\.5 to 172\.6, about level/);
  noDashes(summary);

  const long = [{ id: "a", label: "With a visible AI marker and a long name", group: ARTEMIS.marked }, { id: "b", label: "Without a visible marker in the same period", group: ARTEMIS.same }];
  const groups = groupSummary(groupBars(COHORT_MEASURES, long));
  assert.ok(groups.length <= 200, groups);
  assert.match(groups, /^Median files per change: With a visible AI marker and a long name 9, Without a visible marker in the same period 6/);
  assert.equal(groupSummary(groupBars(COHORT_MEASURES, [{ id: "x", label: "x", group: {} }])), "");
});

test("periodMonths uses cohort.ai's month", () => {
  // 3087 changes at 118.93 a month: the before period of Artemis
  assert.ok(Math.abs(periodMonths("2023-01-01", "2025-03-01") - 3087 / 118.93497863924051) < 0.001);
  assert.equal(periodMonths("2025-03-01", "2023-01-01"), null);
  assert.equal(periodMonths("nope", "2023-01-01"), null);
});

test("period ribbon places the cutoff and the first marker", () => {
  const ribbon = periodRibbon({ windowFrom: "2023-01-01", cutoff: "2025-03-01", windowTo: "2026-11-28T14:04:09Z", firstMarked: "2025-03-24T11:40:16Z" });
  assert.ok(ribbon.cutoff > 0.55 && ribbon.cutoff < 0.56, String(ribbon.cutoff));
  assert.ok(ribbon.firstMarked > ribbon.cutoff && ribbon.firstMarked < 0.6);
  assert.ok(Math.abs(ribbon.beforeMonths - 25.96) < 0.01);
  assert.ok(Math.abs(ribbon.afterMonths - 20.95) < 0.01);
  const empty = periodRibbon({ windowFrom: "", cutoff: "2025-03-01", windowTo: "" });
  assert.equal(empty.cutoff, null);
  assert.equal(empty.firstMarked, null);
  assert.equal(periodRibbon({ windowFrom: "2023-01-01", cutoff: "2025-03-01", windowTo: "2026-01-01", firstMarked: "2022-01-01" }).firstMarked, 0);
});

test("pickReport takes the newest report whose cutoff lies inside its pair", () => {
  const pair = (frame, from, to) => ({ frame, from: { date: from }, to: { date: to } });
  const note = (id, frame, validFrom, cutoff) => ({ id, frame, valid_from: validFrom, payload: { cutoff } });
  const pairs = [pair("pair:a", "2023-01-01T00:00:00Z", "2026-11-28T00:00:00Z"), pair("pair:b", "2026-10-01T00:00:00Z", "2026-11-28T00:00:00Z")];
  const inside = note("n1", "pair:a", "2026-11-01T00:00:00Z", "2025-03-01");
  const newerOutside = note("n2", "pair:b", "2026-11-20T00:00:00Z", "2025-03-01");
  assert.equal(pickReport([inside, newerOutside], pairs), inside);
  const newestInside = note("n3", "pair:a", "2026-11-25T00:00:00Z", "2025-03-01");
  assert.equal(pickReport([inside, newerOutside, newestInside], pairs), newestInside);
  // the cutoff on the later snapshot itself still counts as inside; on the earlier one it does not
  assert.equal(pickReport([note("n4", "pair:b", "2026-11-26T00:00:00Z", "2026-11-28T00:00:00Z")], pairs)?.id, "n4");
  assert.equal(pickReport([note("n5", "pair:b", "2026-11-26T00:00:00Z", "2026-10-01T00:00:00Z")], pairs), null);
  // a report whose pair is not in the export cannot be checked and is taken
  assert.equal(pickReport([note("n6", "pair:gone", "2026-11-26T00:00:00Z", "2025-03-01")], pairs)?.id, "n6");
  assert.equal(pickReport([], pairs), null);
});

// The indexed growth chart (src/lib/indexed.ts): each line relative to its value at the base snapshot.
const { MIN_COUNT_BASE, basePoint, indexChange, indexPoints, indexedLines, indexedSummary, spreadLabels } = await import("../src/lib/indexed.ts");

const point = (label, date, value) => ({ label, date, value, key: true, noteId: `n:${label}` });
const trend = (metric, title, values) => ({
  metric,
  title,
  points: values.map((value, index) => point(index === 1 ? "t0" : `s${index}`, `2025-0${index + 1}-01`, value)),
});

test("indexPoints puts the base at 100 and refuses a missing or zero base", () => {
  const points = [point("a", "2025-01-01", 50), point("t0", "2025-02-01", 200), point("b", "2025-03-01", 452)];
  assert.deepEqual(indexPoints(points, 200).map((entry) => Math.round(entry.index * 1e9) / 1e9), [25, 100, 226]);
  assert.equal(indexPoints(points, 0), null);
  assert.equal(indexPoints(points, null), null);
  assert.equal(indexPoints(points, undefined), null);
  assert.equal(basePoint(points, "t0")?.value, 200);
  assert.equal(basePoint(points, "gone"), null);
});

test("indexedLines orders by movement, drops what has no usable base", () => {
  const lines = indexedLines(
    [
      trend("repo.loc", "Lines of code", [323859, 342038, 716475]),
      trend("repo.module_edges", "Module edges", [327, 349, 789]),
      trend("repo.files", "Files", [0, 0, 6672]),
      trend("repo.cycle_count", "Module cycles", [2, 2, 2]),
      { metric: "repo.cross_module_refs", title: "References between modules", points: [point("s0", "2025-01-01", 10), point("s2", "2025-03-01", 20), point("s3", "2025-04-01", 30)] },
    ],
    "t0",
  );
  // files: base zero; cycles: a count under MIN_COUNT_BASE; references: no point at t0
  assert.deepEqual(lines.map((line) => line.metric), ["repo.module_edges", "repo.loc"]);
  assert.equal(lines[0].change, "+126%");
  assert.equal(lines[1].change, "+109%");
  assert.deepEqual(lines.map((line) => line.lead), [true, false]);
  assert.equal(Math.round(lines[0].last), 226);
  assert.equal(lines[0].base, 349);

  const cycles = indexedLines([trend("repo.cycle_count", "Module cycles", [6, MIN_COUNT_BASE, 9])], "t0");
  assert.equal(cycles.length, 1, "a count at the threshold is drawn");
  assert.equal(indexedLines([trend("repo.cycle_count", "Module cycles", [4, MIN_COUNT_BASE - 1, 9])], "t0").length, 0);
});

test("indexChange rounds as the small charts do", () => {
  assert.equal(indexChange(349, 789), "+126%");
  assert.equal(indexChange(7940, 8173), "+2.9%");
  assert.equal(indexChange(618193, 617426), "-0.1%");
  assert.equal(indexChange(100, 100), "0%");
});

test("indexedLines needs three snapshots", () => {
  const two = { metric: "repo.loc", title: "Lines of code", points: [point("t0", "2025-01-01", 100), point("head", "2026-01-01", 150)] };
  assert.deepEqual(indexedLines([two], "t0"), []);
  assert.deepEqual(indexedLines([], "t0"), []);
});

test("spreadLabels keeps labels apart and inside the range", () => {
  const gap = 14;
  const check = (wanted, top, bottom) => {
    const placed = spreadLabels(wanted, gap, top, bottom);
    assert.equal(placed.length, wanted.length);
    const sorted = [...placed].sort((a, b) => a - b);
    for (let i = 1; i < sorted.length; i++) assert.ok(sorted[i] - sorted[i - 1] >= gap - 1e-9, `${sorted} too close`);
    for (const at of placed) assert.ok(at >= top - 1e-9 && at <= bottom + 1e-9, `${at} outside`);
    return placed;
  };
  // far apart: nothing moves
  assert.deepEqual(check([10, 60, 120], 0, 200), [10, 60, 120]);
  // four lines ending on top of each other (Hadoop): spread around where they want to be, order kept
  const tight = check([100, 101, 102, 103], 0, 200);
  assert.ok(tight[0] < tight[1] && tight[1] < tight[2] && tight[2] < tight[3]);
  assert.ok(Math.abs(tight.reduce((sum, at) => sum + at, 0) / 4 - 101.5) < 1e-9, "the block stays centred on what it wants");
  // the input order is kept in the result
  const shuffled = check([103, 100, 102, 101], 0, 200);
  assert.ok(shuffled[1] < shuffled[3] && shuffled[3] < shuffled[2] && shuffled[2] < shuffled[0]);
  // against the top edge: pushed down, not out
  assert.deepEqual(check([0, 2], 0, 200), [0, 14]);
  // against the bottom edge
  assert.deepEqual(check([199, 200], 0, 200), [186, 200]);
  // Artemis: edges and loc close at the top, files and references close below
  check([20, 34, 48, 55], 0, 200);
  // more labels than fit: spread evenly over the range
  assert.deepEqual(spreadLabels([5, 5, 5], gap, 0, 20), [0, 10, 20]);
  assert.deepEqual(spreadLabels([], gap, 0, 20), []);
});

test("indexedSummary leads with the largest movement and fits one sentence", () => {
  const lines = indexedLines(
    [trend("repo.loc", "Lines of code", [323859, 342038, 716475]), trend("repo.module_edges", "Module edges", [327, 349, 789]), trend("repo.cross_module_refs", "References between modules", [10105, 11259, 20515])],
    "t0",
  );
  const summary = indexedSummary(lines, "t0", "2025-03-01", 3);
  assert.equal(summary, "Module edges +126% since t0; Lines of code +109%; References between modules +82%; cutoff 2025-03-01; 3 changepoints shaded");
  assert.ok(summary.length <= 200);
  noDashes(summary);
});

test("riskHeadline names both risk signals of the marked changes against the same period", () => {
  const said = riskHeadline(ARTEMIS.marked, comparator({ marked: ARTEMIS.marked, unmarked: { n: 3080 }, unmarked_same_period: ARTEMIS.same }));
  assert.equal(
    said.sentence,
    "Changes with a visible AI marker touched a hotspot file more often (48% against 36%) and were reworked within 14 days more often (83.0% against 76.9%) than changes without one in the same period.",
  );
  assert.match(said.detail, /124 changes with a marker and 2,983 without; rework of the 112 and 2,862 with 14 days of follow-up/);
  assert.match(said.detail, /An observed difference, not its cause/);
  assert.match(said.detail, /lower bound/);
  assert.equal(said.footnote, "An observed difference, not its cause: the groups differ in more than the marker, and the marker is a lower bound.");
  noDashes(said.sentence);
  noDashes(said.detail);
});

test("riskHeadline says so when the marked group is lower on a measure", () => {
  // Hadoop: more hotspot files, less rework.
  const marked = { n: 137, share_hotspot: 0.43795620437956206, rework_share: 0.2627118644067797, rework_eligible: 118 };
  const same = { n: 259, share_hotspot: 0.3359073359073359, rework_share: 0.3048780487804878, rework_eligible: 246 };
  const said = riskHeadline(marked, { id: "unmarked_same_period", group: same });
  assert.equal(
    said.sentence,
    "Changes with a visible AI marker touched a hotspot file more often (44% against 34%) but were reworked within 14 days less often (26.3% against 30.5%) than changes without one in the same period.",
  );
  // Within 2 points: about as often, and the other group is all unmarked changes.
  const level = riskHeadline({ ...marked, share_hotspot: 0.345 }, { id: "unmarked", group: same });
  assert.equal(level.sentence, "Changes with a visible AI marker touched a hotspot file about as often (35% against 34%) and were reworked within 14 days less often (26.3% against 30.5%) than changes without one.");
  // A level measure is said first, whichever comes first in the report, and two level ones end on "as".
  const levelLast = riskHeadline({ ...marked, rework_share: 0.3 }, { id: "unmarked", group: same });
  assert.match(levelLast.sentence, /^Changes with a visible AI marker were reworked within 14 days about as often \(30\.0% against 30\.5%\) and touched a hotspot file more often .* than changes without one\.$/);
  const bothLevel = riskHeadline({ ...marked, share_hotspot: 0.345, rework_share: 0.3 }, { id: "unmarked", group: same });
  assert.match(bothLevel.sentence, /about as often \(30\.0% against 30\.5%\) as changes without one\.$/);
});

test("riskHeadline compares nothing for a small group or a small rework base", () => {
  const small = riskHeadline(CHECKY.marked, { id: "unmarked_same_period", group: { n: 26, share_hotspot: 0.38, rework_share: null, rework_eligible: 0 } });
  assert.equal(small.sentence, "Too few changes with a visible AI marker to compare how often they touched a hotspot file or were reworked.");
  assert.equal(small.detail, "12 changes with a marker and 26 changes without one; each group needs at least 100.");
  assert.equal(small.footnote, small.detail);
  assert.doesNotMatch(small.sentence, /more|less/);

  const thinRework = riskHeadline({ ...ARTEMIS.marked, rework_eligible: 80 }, { id: "unmarked_same_period", group: ARTEMIS.same });
  assert.equal(thinRework.sentence, "Changes with a visible AI marker touched a hotspot file more often (48% against 36%) than changes without one in the same period.");
  assert.match(thinRework.detail, /Too few changes with 14 days of follow-up to compare rework \(80 and 2,862\)\./);
  assert.match(thinRework.footnote, /^Too few changes with 14 days of follow-up to compare rework \(80 and 2,862\)\. An observed difference, not its cause/);

  const unmeasured = riskHeadline({ ...ARTEMIS.marked, rework_share: null }, { id: "unmarked_same_period", group: ARTEMIS.same });
  assert.match(unmeasured.detail, /Rework within 14 days was not measured\./);
  assert.equal(riskHeadline(ARTEMIS.marked, null), null);
});

const { AGENTIC_MILESTONES, milestoneMarks } = await import("../src/lib/milestones.ts");

test("milestones after the cutoff are placed on the strip and close ones share a tick", () => {
  const window = { windowFrom: "2023-01-01", cutoff: "2025-03-01", windowTo: "2026-11-28T14:04:09Z" };
  const marks = milestoneMarks(window);
  const items = marks.flatMap((mark) => mark.items);
  assert.equal(items.length, AGENTIC_MILESTONES.length);
  assert.ok(marks.every((mark) => mark.at > periodRibbon(window).cutoff && mark.at <= 1));
  // Codex, the Copilot coding agent and Claude Code GA came within a week in May 2025, a month after Codex CLI.
  assert.deepEqual(marks[0].items.map((item) => item.label), ["Codex CLI", "Codex", "Copilot coding agent", "Claude Code GA"]);
  // On a short history the same month is wide enough to give Codex CLI a marker of its own.
  const short = milestoneMarks({ windowFrom: "2024-09-01", cutoff: "2025-03-01", windowTo: "2025-09-01" });
  assert.deepEqual(short.map((mark) => mark.items.length), [1, 3, 1]);
  assert.ok(marks.every((mark, index) => index === 0 || mark.at - marks[index - 1].at >= 0.028));
});

test("milestones outside the history or before the cutoff are left out", () => {
  assert.deepEqual(milestoneMarks({ windowFrom: "2023-01-01", cutoff: "2025-03-01", windowTo: "2025-05-01" }).flatMap((mark) => mark.items.map((item) => item.label)), ["Codex CLI"]);
  assert.deepEqual(milestoneMarks({ windowFrom: "2023-01-01", cutoff: "2026-01-01", windowTo: "2026-11-28" }).flatMap((mark) => mark.items.map((item) => item.label)), ["GPT-5.3-Codex", "Cursor 3"]);
  assert.deepEqual(milestoneMarks({ windowFrom: "", cutoff: "2025-03-01", windowTo: "" }), []);
});
