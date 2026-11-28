import type { Metadata } from "next";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { DataTable, type Column } from "@/components/DataTable";
import { DirectionMark, LocationList } from "@/components/DriftMarks";
import { EmptyState } from "@/components/EmptyState";
import { NoteLink } from "@/components/NoteLink";
import { NoteRef } from "@/components/NoteRef";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { Tiles } from "@/components/Tiles";
import { VerdictCell } from "@/components/VerdictCell";
import { ReviewForm } from "@/components/ReviewForm";
import { canReview, currentViewer } from "@/lib/viewer";
import { AdrTimeline } from "@/components/views/AdrTimeline";
import { getManifest, getNoteIndex, getNotes } from "@/lib/board";
import { CANDIDATE_CAP, loadDecisions, loadRejected, loadRules, ruleTotals, type RuleInfo } from "@/lib/decisions";
import { driftItems, driftVerdicts, listPairs, type DriftItem, type PairInfo, type Verdict } from "@/lib/drift";
import { formatDate, formatInt, githubUrl, headSnapshot } from "@/lib/format";
import { findingsHref } from "@/lib/links";
import { str } from "@/lib/payload";
import type { Note, Snapshot } from "@/lib/types";

import styles from "./page.module.css";

export const metadata: Metadata = { title: "Decisions" };

const RULE_TYPE: Record<string, string> = { allowed_access: "allowed access", forbidden_dependency: "forbidden dependency" };
const RULE_ORIGIN: Record<string, string> = { documented: "documented", architecture_test: "architecture test" };
/** Violations listed per rule before the link to the findings takes over. */
const LISTED = 5;

interface Against {
  item: DriftItem;
  pair: PairInfo;
  verdict: Verdict;
  decisions: Note[];
}

const plural = (count: number, one: string, many: string) => `${formatInt(count)} ${count === 1 ? one : many}`;

interface SnapshotCount {
  snapshot: Snapshot;
  /** Rule violations at the snapshot: module pairs that break a rule, as the detector states them. */
  count: number;
  unchecked: number;
  /** True when the export states no totals and a rule reached the cap of the detector: the count is a lower bound. */
  capped: boolean;
  /** Imports behind these violations. */
  imports: number;
  /** False when the imports are only a lower bound. */
  importsExact: boolean;
  /** Violations that are findings in the export. Fewer than the count when the cap of the detector cut the list. */
  written: number;
}

/** "at least 40" for a lower bound, else the number. */
const countText = (count: number, exact: boolean) => (exact ? formatInt(count) : `at least ${formatInt(count)}`);

function snapshotCountText(entry: SnapshotCount, rules: number): string {
  return entry.unchecked === rules ? "not checked" : countText(entry.count, !entry.capped && entry.unchecked === 0);
}

/** How a count moved from the first to the last snapshot, as one sentence. */
function movement(first: SnapshotCount, last: SnapshotCount): string {
  const text = (entry: SnapshotCount) => `${countText(entry.count, !entry.capped)} at ${entry.snapshot.label} (${formatDate(entry.snapshot.date)})`;
  if (first.count === last.count) return `Rule violations stayed at ${text(first)} and ${text(last)}.`;
  return `Rule violations ${last.count < first.count ? "fell" : "rose"} from ${text(first)} to ${text(last)}.`;
}

export default async function DecisionsPage(props: PageProps<"/[repo]/adrs">) {
  const { repo } = await props.params;
  const [manifest, { decisions }, rejected, rules, pairs, verdicts, index, changepoints] = await Promise.all([
    getManifest(repo),
    loadDecisions(repo),
    loadRejected(repo),
    loadRules(repo),
    listPairs(repo),
    driftVerdicts(repo),
    getNoteIndex(repo),
    getNotes(repo, "drift.changepoint"),
  ]);
  const name = manifest?.display_name ?? repo;
  const reviewer = canReview((await currentViewer())?.role);

  if (decisions.length === 0 && rules.length === 0 && rejected.length === 0) {
    return (
      <div className="stack">
        <PageHeader eyebrow="Decisions" title={`Architecture decisions of ${name}`} />
        <EmptyState title={`${name} has no decision record and no rule`}>
          <p>
            The repository holds no file that records an architecture decision, and the configuration of this analysis names no architecture rule for it. So
            there is nothing to check the code against.
          </p>
          <p>
            {changepoints.length === 0
              ? "A draft of a decision is derived for a step of the history in which the module structure changed more than in the other steps, and for a change whose title reads like a decision. No draft was written for this repository."
              : "A draft of a decision is derived for a step of the history in which the module structure changed more than in the other steps, and for a change whose title reads like a decision. The export holds such steps, but no draft for them."}
          </p>
        </EmptyState>
      </div>
    );
  }

  const against: Against[] = [];
  for (const pair of pairs) {
    for (const item of await driftItems(repo, pair)) {
      const verdict = verdicts.get(item.note.id);
      if (!verdict || !(verdict.verdict === "against_goal" || verdict.againstDerivedAdr)) continue;
      const cited = verdict.basis.map((id) => index.get(id)).filter((note): note is Note => note !== undefined && (note.kind === "adr" || note.kind === "rule"));
      against.push({ item, pair, verdict, decisions: cited });
    }
  }

  const documented = decisions.filter((decision) => decision.origin === "documented").length;
  const derived = decisions.filter((decision) => decision.origin === "derived").length;
  const confirmed = decisions.length - documented - derived;
  // The time line holds what is stated or reviewed, and drafts whose reason a pull request states.
  // A draft without a stated reason is a guess: it waits below for someone who knows the reason.
  const line = decisions.filter((decision) => decision.tier !== "guess").map((decision) => decision.note.id);
  const guesses = decisions.filter((decision) => decision.tier === "guess").map((decision) => decision.note.id);
  const github = manifest?.github;
  const snapshots = manifest?.snapshots ?? [];
  const head = headSnapshot(manifest);
  const commit = head?.commit;

  // A violation is a module pair that breaks a rule at one snapshot. The detector states the true numbers per
  // rule and snapshot, because it writes only the largest pairs as findings.
  const perSnapshot: SnapshotCount[] = snapshots.map((snapshot) => {
    const totals = rules.map((rule) => ruleTotals(rule, snapshot.frame)).filter((entry) => entry !== null);
    return {
      snapshot,
      unchecked: rules.length - totals.length,
      count: totals.reduce((sum, entry) => sum + entry.pairs, 0),
      capped: totals.some((entry) => !entry.exact),
      imports: totals.reduce((sum, entry) => sum + entry.imports, 0),
      importsExact: totals.every((entry) => entry.importsExact),
      written: totals.reduce((sum, entry) => sum + entry.written, 0),
    };
  });
  const highest = Math.max(1, ...perSnapshot.map((entry) => entry.count));
  const first = perSnapshot[0];
  const last = perSnapshot.at(-1);
  const atHead = perSnapshot.find((entry) => entry.snapshot.frame === head?.frame);
  const anyViolation = perSnapshot.some((entry) => entry.count > 0);
  const anyCapped = perSnapshot.some((entry) => entry.capped);
  const anyUnchecked = perSnapshot.some((entry) => entry.unchecked > 0);
  const cut = perSnapshot.filter((entry) => entry.written < entry.count);

  const ruleColumns: Column<RuleInfo>[] = [
    {
      id: "rule",
      header: "Rule",
      cell: (rule) => (
        <span className={styles.rule}>
          <NoteLink repo={repo} id={rule.note.id} className={styles.ruleTitle}>
            {rule.title}
          </NoteLink>
          <span className={styles.ruleId}>
            {rule.ruleId} · {RULE_TYPE[rule.type] ?? (rule.type || "unknown type")}
          </span>
          {rule.description ? <span className={styles.description}>{rule.description}</span> : null}
        </span>
      ),
    },
    {
      id: "origin",
      header: "Stated by",
      cell: (rule) => {
        const url = rule.sourcePath ? githubUrl(github, { commit, path: rule.sourcePath }) : null;
        const file = rule.sourcePath.split("/").at(-1);
        return (
          <span className={styles.origin}>
            <Chip>{RULE_ORIGIN[rule.origin] ?? rule.origin}</Chip>
            {rule.sourcePath ? (
              url ? (
                <a href={url} target="_blank" rel="noreferrer" className={styles.file} title={rule.sourcePath}>
                  {file}
                </a>
              ) : (
                <span className={styles.file} title={rule.sourcePath}>
                  {file}
                </span>
              )
            ) : null}
          </span>
        );
      },
    },
    {
      id: "approximation",
      header: "How it is checked",
      cell: (rule) => (rule.approximation ? <span className={styles.approximation}>{rule.approximation}</span> : <span className="faint">checked as stated</span>),
    },
    {
      id: "violations",
      header: "Violations per snapshot",
      cell: (rule) => {
        const current = head ? rule.violations.filter((violation) => violation.frame === head.frame) : [];
        return (
          <span className={styles.violations}>
            <span className={styles.counts}>
              {snapshots.map((snapshot) => {
                const totals = ruleTotals(rule, snapshot.frame);
                if (!totals) return <span key={snapshot.frame} className="faint">{snapshot.label} <b>not checked</b></span>;
                const title = `${countText(totals.pairs, totals.exact)} ${totals.pairs === 1 ? "violation" : "violations"} with ${totals.importsExact ? "" : "at least "}${plural(totals.imports, "import", "imports")} at ${snapshot.label} (${formatDate(snapshot.date)})`;
                return (
                  <span key={snapshot.frame} className={totals.pairs > 0 ? styles.broken : styles.kept} title={title}>
                    {snapshot.label} <b>{countText(totals.pairs, totals.exact)}</b>
                  </span>
                );
              })}
            </span>
            {current.length > 0 ? (
              <ul>
                {current.slice(0, LISTED).map((violation) => {
                  const target = violation.ranked ?? violation.finding;
                  return (
                    <li key={violation.finding.id}>
                      <NoteRef repo={repo} note={target} id={target.id} label={violation.title} bare />
                    </li>
                  );
                })}
                {current.length > LISTED && head ? (
                  <li>
                    <AppLink href={findingsHref(repo, { snapshot: head.label, detector: "rule_violation" })}>all {current.length} at {head.label}</AppLink>
                  </li>
                ) : null}
              </ul>
            ) : null}
          </span>
        );
      },
    },
  ];

  const againstColumns: Column<Against>[] = [
    {
      id: "item",
      header: "Drift item",
      cell: (row) => (
        <span className={styles.rule}>
          <NoteLink repo={repo} id={row.item.note.id} className={styles.ruleTitle} title={row.item.note.summary}>
            {row.item.title}
          </NoteLink>
          <span className={styles.ruleId}>{row.pair.label}</span>
        </span>
      ),
    },
    { id: "direction", header: "Direction", nowrap: true, cell: (row) => <DirectionMark direction={row.item.direction} /> },
    { id: "verdict", header: "Verdict", cell: (row) => <VerdictCell repo={repo} verdict={row.verdict} notes={index} compact /> },
    {
      id: "decision",
      header: "Decision",
      cell: (row) =>
        row.decisions.length === 0 ? (
          <span className="faint">none cited</span>
        ) : (
          <ul className={styles.cited}>
            {row.decisions.map((note) => {
              const isDerived = note.kind === "adr" && str(note.payload.origin) === "derived";
              return (
                <li key={note.id}>
                  <NoteRef repo={repo} note={note} id={note.id} label={`${str(note.payload.adr_id, str(note.payload.rule_id))}: ${str(note.payload.title, note.summary)}`} bare />
                  {isDerived ? (
                    <Chip tone="llm" title="A reasoned guess written from the history">
                      draft, not confirmed
                    </Chip>
                  ) : (
                    <Chip>{note.kind === "rule" ? "rule" : str(note.payload.origin, "documented")}</Chip>
                  )}
                </li>
              );
            })}
          </ul>
        ),
    },
    {
      id: "reading",
      header: "Reading",
      cell: (row) =>
        row.verdict.againstDerivedAdr ? (
          <span className={styles.reading}>A signal. The decision is a draft, so this is not a violation.</span>
        ) : (
          <span className={styles.reading}>Runs against a stated goal.</span>
        ),
    },
    { id: "code", header: "Code", cell: (row) => <LocationList locations={row.item.locations} github={github} commit={row.pair.toCommit} max={1} /> },
  ];

  return (
    <div className="stack">
      <PageHeader
        eyebrow="Decisions"
        title={`Architecture decisions of ${name}`}
        meta={
          <>
            <span>{plural(documented, "documented decision", "documented decisions")}</span>
            <span>{plural(derived + confirmed, "derived decision", "derived decisions")}</span>
            <span>{plural(rules.length, "rule", "rules")}</span>
          </>
        }
      />

      {documented === 0 ? (
        <p className={styles.notice}>
          <b>{name} has no decision records in its repository.</b>{" "}
          {decisions.length > 0
            ? `The ${decisions.length === 1 ? "decision" : `${decisions.length} decisions`} below ${decisions.length === 1 ? "is a draft" : "are drafts"} that a model derived from the history: for the steps in which the module structure changed most, and for single changes that read like a decision. A draft causes no rule violation until a reviewer confirms it. Drift against a draft counts as a signal only.`
            : "No draft was derived from its history either. The rules below are what the repository states about its own structure."}
        </p>
      ) : null}

      <Tiles
        items={[
          { label: "Documented", value: formatInt(documented), hint: "stated by a file in the repository" },
          { label: "Derived drafts", value: formatInt(derived), hint: `${guesses.length} without a stated reason, ${confirmed} more confirmed, ${rejected.length} rejected` },
          { label: "Rules", value: formatInt(rules.length), hint: "see checks by snapshot" },
          {
            label: `Violations at ${head?.label ?? "head"}`,
            value: atHead && rules.length ? snapshotCountText(atHead, rules.length) : "0",
            hint: first && last && first !== last ? `${snapshotCountText(first, rules.length)} at ${first.snapshot.label}` : "of rules and documented decisions",
          },
          { label: "Drift against decisions", value: formatInt(against.length), hint: `${against.filter((row) => row.verdict.againstDerivedAdr).length} of them signals only` },
        ]}
      />

      <div className="grid">
        {rules.length > 0 && perSnapshot.length > 0 ? (
          <Panel title="Rule violations per snapshot" tag="module pairs that break a rule, as the detector rule_violation counts them at each key snapshot" id="violations">
            {(anyViolation || anyUnchecked) && first && last ? (
              <>
                <p className={styles.lead}>
                  {anyUnchecked
                    ? "Some rules were not checked. Counts cover the rules checked at each snapshot."
                    : first === last ? `${plural(first.count, "rule violation", "rule violations")} at ${first.snapshot.label}.` : movement(first, last)}
                </p>
                <ol className={styles.bars}>
                  {perSnapshot.map((entry) => (
                    <li key={entry.snapshot.frame}>
                      <span className={styles.barLabel}>
                        <span className="mono">{entry.snapshot.label}</span>
                        <span className="num">{formatDate(entry.snapshot.date)}</span>
                      </span>
                      <span className={styles.barTrack}>
                        {/* the bar has a lane of its own, so its length is linear in the count */}
                        <span className={styles.barLane}>{entry.count > 0 ? <i style={{ width: `${((entry.count / highest) * 100).toFixed(2)}%` }} /> : null}</span>
                        {entry.unchecked === rules.length ? (
                          <span className={styles.barValue}>not checked</span>
                        ) : (
                          <AppLink
                            href={findingsHref(repo, { snapshot: entry.snapshot.label, detector: "rule_violation" })}
                            className={styles.barValue}
                            title={`Open the rule violations at ${entry.snapshot.label}`}
                          >
                            {snapshotCountText(entry, rules.length)}
                          </AppLink>
                        )}
                        <span className={styles.barImports}>
                          {entry.count > 0 ? `${entry.importsExact ? "" : "at least "}${plural(entry.imports, "import", "imports")}` : ""}
                        </span>
                      </span>
                    </li>
                  ))}
                </ol>
                <p className={styles.barNote}>
                  One violation per rule, source module and target module. Each count opens the findings of that snapshot, down to the import lines.
                  {cut.length > 0
                    ? ` The detector writes only the largest violations of a rule as findings: ${cut.map((entry) => `${formatInt(entry.written)} of ${formatInt(entry.count)} at ${entry.snapshot.label}`).join(", ")}. The counts and the imports are the true numbers.`
                    : ""}
                  {anyCapped
                    ? ` This export does not state the true numbers. The counts come from the ranking, and the detector writes at most ${CANDIDATE_CAP} findings per rule and snapshot, the largest first, so a count of ${CANDIDATE_CAP} means at least ${CANDIDATE_CAP}.`
                    : ""}
                </p>
              </>
            ) : (
              <p className={styles.lead}>
                {rules.length === 1 ? "The rule has no violations" : `None of the ${rules.length} rules is violated`} at {perSnapshot.map((entry) => entry.snapshot.label).join(" or ")}.
              </p>
            )}
          </Panel>
        ) : null}

        <Panel title={documented === 0 && decisions.length > 0 ? "Drafts derived from the history" : "Time line"} tag="oldest first" id="timeline">
          {line.length > 0 ? <AdrTimeline repo={repo} notes={line} review={reviewer} linkable={guesses} /> : <p className={styles.lead}>No decision is documented, confirmed or backed by a stated reason yet.</p>}
          {guesses.length > 0 ? (
            <details className={styles.fold} id="guesses">
              <summary>
                {plural(guesses.length, "guess", "guesses")}: drafts for which no pull request or issue states a reason
              </summary>
              <p className={styles.lead}>The history shows that something changed, not why. A reviewer who knows the reason can confirm such a draft with a correction.</p>
              <AdrTimeline repo={repo} notes={guesses} review={reviewer} linkable={line} />
            </details>
          ) : null}
          {rejected.length > 0 ? (
            <details className={styles.fold} id="rejected">
              <summary>Rejected: {rejected.length}</summary>
              <ul className={styles.rejected}>
                {rejected.map((entry) => (
                  <li key={entry.note.id}>
                    <div>
                      <span className="mono">{entry.adrId}</span> <b>{entry.title}</b> {entry.date ? <span className="muted">({entry.date})</span> : null}
                    </div>
                    <div className="muted">
                      Rejected by <b>{entry.review.reviewer}</b> on {entry.review.at.slice(0, 10)}
                      {entry.review.comment ? `: ${entry.review.comment}` : "."}
                    </div>
                    {entry.decision ? <div>{entry.decision}</div> : null}
                    {reviewer ? <ReviewForm repo={repo} adrId={entry.adrId} reviewed rejected /> : null}
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
        </Panel>

        <Panel title="Rules" tag="what the repository states about its own structure" id="rules" flush>
          <div className={styles.rules}>
            <DataTable columns={ruleColumns} rows={rules} rowKey={(rule) => rule.note.id} empty="The export holds no rule." />
          </div>
        </Panel>

        <Panel title="Drift against decisions" tag="verdicts of the decision model: against the goal, or against a derived decision" id="against" flush>
          <DataTable columns={againstColumns} rows={against} rowKey={(row) => row.item.note.id} empty="No drift item runs against a decision." />
        </Panel>
      </div>
    </div>
  );
}
