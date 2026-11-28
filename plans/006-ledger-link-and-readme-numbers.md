# Plan 006: The verdict ledger links only rows with findings at head, and the README states the current numbers

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 7af20e9..HEAD -- dashboard/src/components/briefing/VerdictLedger.tsx dashboard/src/lib/verdict.ts dashboard/scripts/verdict.test.mjs README.md results/kafka/manifest.json results/hadoop/manifest.json`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition. A changed `results/*/manifest.json`
> is no STOP: then use the numbers the script of step 4 prints.

## Status

- **Priority**: P1 (before the submission: the start page and the README are what the jury sees first)
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none
- **Category**: bug + docs
- **Planned at**: commit `7af20e9`, 2026-11-28

## Why this matters

Two small things the jury meets first:

1. **Start page.** The verdict ledger ("Is the project better than before?") marks a row with "›" and says "A
   measure marked › opens the findings behind its count." A row whose count at head fell to 0 (for example all
   rule violations fixed since t0, the success story of the ledger) still gets the link, and the click lands on
   "No ranked finding matches these filters". The detector set behind the link is also built from the ranked
   findings of every snapshot, not of head.
2. **README.** The results table states 14 snapshots, 136 runs and 0.485 USD for Kafka, and 14, 124, 0.466 USD
   for Hadoop. The committed manifests say 28 / 234 / 1.564 USD and 27 / 223 / 1.338 USD. The total spend line
   says 0.707 and 0.471 USD; the manifests say 2.698 and 2.357 USD. The sentence "For Kafka and Hadoop more than
   nine tenths of the cost are the ten judgments and the topics that Sonnet writes" is wrong for the current
   runs: they used `claude-opus-5-5`, and `judge.finding` plus `briefing.today` are most of the cost.

## Current state

- `dashboard/src/components/briefing/VerdictLedger.tsx:22-34`:
  ```tsx
  interface RowLinks {
    /** The findings list of the row's detector: the "›" marks only this link, so the footnote holds for every mark. */
    findings: string | null;
    /** The page that measures the median files per change the same way, for that one row. */
    compare: string | null;
  }

  function rowLinks(repo: string, row: LedgerRow, kinds: Record<string, number>, detectors: ReadonlySet<string>): RowLinks {
    // No count at head, nothing to open; a detector without a finding in the export would open an empty list.
    const findings = row.detector && row.to.count !== null && detectors.has(row.detector) ? findingsHref(repo, { detector: row.detector }) : null;
    const compare = row.id === "files_per_change" && row.to.value !== null && (kinds["cohort.report"] ?? 0) > 0 ? `/${encodeURIComponent(repo)}/bonus` : null;
    return { findings, compare };
  }
  ```
- `VerdictLedger.tsx:168-175`:
  ```tsx
    const [manifest, known, ranked] = await Promise.all([getManifest(repo), getNoteIndex(repo), getNotes(repo, "finding.ranked")]);
    const detectors = new Set(ranked.map((note) => str(rec(note.payload).detector)).filter(Boolean));
  ...
    const links = new Map(ledger.rows.map((row) => [row.id, rowLinks(repo, row, kinds, detectors)]));
  ```
- `findingsHref(repo, { detector })` (`dashboard/src/lib/links.ts`, no imports, pure) opens the findings page,
  which defaults to the head snapshot.
- `dashboard/src/lib/verdict.ts` is pure (comment: "It imports nothing server-only, so the wording can be tested
  with plain node"). `ledger.to` is `{ label, commit, date }`. A note of the head snapshot has
  `frame === "snap:" + commit.slice(0, 12)` (for example `snap:1eee080cdfbe`).
- `dashboard/scripts/verdict.test.mjs` imports from `../src/lib/verdict.ts` and has a `row(fields)` helper that
  builds a `LedgerRow` (`to: { count: 1, value: 0.0014, at_least: false }`, etc.). Run: `pnpm test:verdict`.
- `README.md:276-280` (the table) and `README.md:288-295` (the paragraph after it):
  ```
  | Kafka (`apache/kafka`) | `45f932819e9c`, 2025-02-28 | `1eee080cdfbe`, 2026-11-27 | 14 | 136 | 204 | 256,553 | 20,604 | 0.485 USD |
  | Hadoop (`apache/hadoop`) | `e5615d89da64`, 2025-02-28 | `429bf2ee95ad`, 2026-11-27 | 14 | 124 | 220 | 225,908 | 16,778 | 0.466 USD |
  ...
  states 8.703 USD (Artemis, of which 6.64 USD built the record of decisions), 0.707 USD (Kafka) and 0.471 USD (Hadoop) in all. ...
  model would (`head_source` in the manifest, docs/adr/0264). For Kafka and Hadoop more than nine tenths of the
  cost are the ten judgments and the topics that Sonnet writes. With Haiku for every thinker an analysis costs
  ```
  The Artemis row is current and must not change.
- Numbers read from `results/kafka/manifest.json` and `results/hadoop/manifest.json` at planning time:

  | Repo | Snapshots | Current runs | Tokens in | Tokens out | Cost (`usage_analysis`) | Board total (`usage.cost_usd`) | Biggest costs of current runs |
  |---|---|---|---|---|---|---|---|
  | Kafka | 28 | 234 | 477,035 | 41,101 | 1.564 USD | 2.698 USD | judge.finding 0.567, briefing.today 0.444, adr.retro 0.346; model claude-opus-5-5 |
  | Hadoop | 27 | 223 | 372,630 | 33,387 | 1.338 USD | 2.357 USD | judge.finding 0.570, briefing.today 0.556, answer.agent 0.159; model claude-opus-5-5 |

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Install | `cd dashboard && pnpm install --frozen-lockfile` | exit 0 |
| Ledger tests | `cd dashboard && pnpm test:verdict` | `ℹ fail 0` |
| Lint, types | `cd dashboard && pnpm lint && pnpm typecheck` | exit 0 |
| Numbers | the script of step 4 | prints one line per repo |

## Scope

**In scope**: `dashboard/src/lib/verdict.ts` (add one exported function), `dashboard/src/components/briefing/VerdictLedger.tsx`,
`dashboard/scripts/verdict.test.mjs`, `README.md` (the Kafka and Hadoop rows, the two sentences quoted above, and
the sentence about Kafka and Hadoop in the paragraph "Later the same day ..." named in step 5).

**Out of scope**: the Artemis row and every other README section, `results/`, the Python side.

## Git workflow

- Branch `fix/ledger-link-and-readme-numbers` from the latest `origin/main`. Two commits, for example
  `fix(dashboard): link a ledger row only when head has findings behind it` and
  `docs: state the current numbers of the Kafka and Hadoop analyses`.
- Push and open a PR. **Do NOT merge** without the maintainer (a merge deploys and restarts the watcher).

## Steps

### Step 1: Move the link rule into `verdict.ts` and fix it

In `dashboard/src/lib/verdict.ts`, add `import { findingsHref } from "./links";` and export:

```ts
export interface LedgerLinks {
  /** The findings list of the row's detector at head: the "›" marks only this link, so the footnote holds for every mark. */
  findings: string | null;
  /** The page that measures the median files per change the same way, for that one row. */
  compare: string | null;
}

/** The links of one ledger row. A row links its findings only when head has some: a count of 0 opens nothing. */
export function ledgerLinks(repo: string, row: LedgerRow, kinds: Record<string, number>, detectorsAtHead: ReadonlySet<string>): LedgerLinks {
  const findings = row.detector && (row.to.count ?? 0) > 0 && detectorsAtHead.has(row.detector) ? findingsHref(repo, { detector: row.detector }) : null;
  const compare = row.id === "files_per_change" && row.to.value !== null && (kinds["cohort.report"] ?? 0) > 0 ? `/${encodeURIComponent(repo)}/bonus` : null;
  return { findings, compare };
}
```

In `VerdictLedger.tsx`: delete `interface RowLinks` and `function rowLinks`, import `ledgerLinks` from
`@/lib/verdict`, build the detector set from head only, and use the new function:

```tsx
  const headFrame = `snap:${ledger.to.commit.slice(0, 12)}`;
  const detectors = new Set(ranked.filter((note) => note.frame === headFrame).map((note) => str(rec(note.payload).detector)).filter(Boolean));
  ...
  const links = new Map(ledger.rows.map((row) => [row.id, ledgerLinks(repo, row, kinds, detectors)]));
```

**Verify**: `cd dashboard && pnpm lint && pnpm typecheck` → exit 0.

### Step 2: Test the rule

In `dashboard/scripts/verdict.test.mjs`, add `ledgerLinks` to the import list of
`await import("../src/lib/verdict.ts")` and add this test. It uses plain objects with the `LedgerRow` fields the
function reads (`id`, `detector`, `to`), not the `row()` helper of the file, which builds the raw note payload:

```js
test("a ledger row links its findings only when head has some", () => {
  const head = new Set(["rules"]);
  const at = (count, detector = "rules") => ({ id: "rule_violations", detector, to: { count, value: count, atLeast: false } });
  assert.equal(ledgerLinks("r", at(3), {}, head).findings, "/r/findings?detector=rules");
  assert.equal(ledgerLinks("r", at(0), {}, head).findings, null);
  assert.equal(ledgerLinks("r", at(null), {}, head).findings, null);
  assert.equal(ledgerLinks("r", at(3, "cycle"), {}, head).findings, null);
});
```

**Verify**: `cd dashboard && pnpm test:verdict` → `ℹ fail 0`, one more test than before (15 at planning time).

### Step 3: Look at it on the sample data

`cd dashboard && pnpm dev:sample`, open `http://localhost:3000/sample` (or the repo name listed on
`http://localhost:3000/`), find the card "Is the project better than before?". Every row marked "›" must open a
findings list that is not empty.

**Verify**: write in the PR text which rows have "›" and that each opened a non-empty list. If the sample has no
verdict ledger, say so.

### Step 4: Compute the README numbers from the manifests

From the repository root run:

```sh
python3 -I - <<'EOF'
import json
for r in ("kafka", "hadoop"):
    m = json.load(open(f"results/{r}/manifest.json"))
    s = m["snapshots"]; ua = m["usage_analysis"]
    head = next(x for x in s if x["label"] == "head")
    ranked = json.load(open(f"results/{r}/notes/finding.ranked.json"))
    notes = ranked["notes"] if isinstance(ranked, dict) else ranked
    at_head = sum(1 for n in notes if n.get("frame") == head["frame"] and n.get("current", True))
    runs = sum(1 for x in m["runs"] if x.get("current"))
    print(r, len(s), runs, at_head, f"{ua['input_tokens']:,}", f"{ua['output_tokens']:,}",
          f"{ua['cost_usd']:.3f}", f"{m['usage']['cost_usd']:.3f}")
EOF
```

Expected at planning time: `kafka 28 234 204 477,035 41,101 1.564 2.698` and
`hadoop 27 223 220 372,630 33,387 1.338 2.357`. If the "findings at head" number differs from the README's
204 / 220, use the printed one.

**Verify**: the script prints two lines.

### Step 5: Update the README

In `README.md`:
- In the Kafka and Hadoop rows, replace Snapshots, Runs, Findings at `head` (only if it differs), Tokens in,
  Tokens out and Cost with the printed values (`1.564 USD`, `1.338 USD`). Keep the t0 and head columns.
- In the sentence with "in all", replace `0.707 USD (Kafka) and 0.471 USD (Hadoop)` with the printed board totals.
- Replace "For Kafka and Hadoop more than nine tenths of the cost are the ten judgments and the topics that
  Sonnet writes." with "For Kafka and Hadoop most of the cost are the judgments and the briefings of the day,
  written by `claude-opus-5-5`."
- In the paragraph that starts "Later the same day the model thinkers of Artemis ran again", replace the sentence
  "For Kafka and Hadoop only `answer.agent` ran again with Opus, so the saved questions carry the answers the
  deployed dashboard gives." with "For Kafka and Hadoop the current runs of `judge.finding`, `topic.cluster`,
  `briefing.today` and `answer.agent` (for Kafka also `adr.retro`) were written by `claude-opus-5-5`, as the
  `model` of each run in `manifest.json` shows." Check it first with:
  `python3 -I -c "import json; [print(r, sorted({(x['thinker'], x['model']) for x in json.load(open(f'results/{r}/manifest.json'))['runs'] if x.get('current') and x.get('model')})) for r in ('kafka','hadoop')]"`.
  At planning time it listed `claude-opus-5-5` for those thinkers and `jev-1.14.0` for `classify.drift` and
  `triage.finding`. If it lists other models, write the models it lists instead.
- Leave the opening paragraph of the section ("Each was run on 2026-11-28 from an empty board ...") as it is: it
  tells how the first runs were made.

**Verify**: `grep -n "^| Kafka\|^| Hadoop" README.md` shows the new numbers, `grep -c "nine tenths" README.md` → 0,
and `grep -c "only \`answer.agent\` ran again with Opus" README.md` → 0.

## Test plan

- New test in `dashboard/scripts/verdict.test.mjs` for `ledgerLinks` (four cases above).
- Manual check of step 3 on the sample data.

## Done criteria

- [ ] `cd dashboard && pnpm lint && pnpm typecheck && pnpm test:verdict` exit 0
- [ ] `grep -n "function rowLinks" dashboard/src/components/briefing/VerdictLedger.tsx` → no match
- [ ] `grep -n "(row.to.count ?? 0) > 0" dashboard/src/lib/verdict.ts` → 1 match
- [ ] README rows and sentences updated as in step 5
- [ ] `git status` shows only in-scope files
- [ ] `plans/README.md` status row updated

## STOP conditions

- `ledger.to.commit` is not a full commit, or ranked notes at head do not have `frame === "snap:" + commit[:12]`
  (check one note in `dashboard/sample-results/sample/notes/finding.ranked.json`). Report what you see.
- The README table has a different column order than the excerpt.

## Maintenance notes

- When the analyses in `results/` are run again, the README rows must be updated with the script of step 4.
  A later plan could let the export write this table; not part of this plan.
