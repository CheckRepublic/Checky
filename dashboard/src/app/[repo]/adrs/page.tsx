import type { Metadata } from "next";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { HashTabs, type HashTab } from "@/components/HashTabs";
import { DataTable, type Column } from "@/components/DataTable";
import { DirectionMark, LocationList } from "@/components/DriftMarks";
import { EmptyState } from "@/components/EmptyState";
import { NoteLink } from "@/components/NoteLink";
import { NoteRef } from "@/components/NoteRef";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Tiles } from "@/components/Tiles";
import { VerdictCell } from "@/components/VerdictCell";
import { DecisionListControls } from "@/components/DecisionListControls";
import { ApplyReviews } from "@/components/ApplyReviews";
import { ReviewForm } from "@/components/ReviewForm";
import { AdrTimeline, DecisionStripFor } from "@/components/views/AdrTimeline";
import { applyingReviews } from "@/lib/applyReviews";
import { getManifest, getNoteIndex, getNotes } from "@/lib/board";
import { detectorCap } from "@/lib/board";
import { loadCoverage, loadDecisions, loadRejected, loadRules, ruleTotals, type RuleInfo } from "@/lib/decisions";
import { driftItems, driftVerdicts, listPairs, type DriftItem, type PairInfo, type Verdict } from "@/lib/drift";
import { formatDate, formatInt, githubUrl, headSnapshot } from "@/lib/format";
import { findingsHref } from "@/lib/links";
import { str } from "@/lib/payload";
import type { Note, Snapshot } from "@/lib/types";
import { canReview, currentViewer } from "@/lib/viewer";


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
  const [manifest, { decisions: every, links }, coverage, rejected, rules, pairs, verdicts, index, changepoints] = await Promise.all([
    getManifest(repo),
    loadDecisions(repo),
    loadCoverage(repo),
    loadRejected(repo),
    loadRules(repo),
    listPairs(repo),
    driftVerdicts(repo),
    getNoteIndex(repo),
    getNotes(repo, "drift.changepoint"),
  ]);
  const name = manifest?.display_name ?? repo;
  // A draft that restates another decision (the same choice came from two occasions, or the team wrote it
  // down) is folded into that one: it is listed at the end and counts nowhere else.
  const restated = every.filter((decision) => decision.restates !== null);
  const decisions = every.filter((decision) => decision.restates === null);
  const reviewer = canReview((await currentViewer())?.role);
  const waiting = manifest?.reviews_waiting ?? { pending: 0, since: null };

  if (decisions.length === 0 && rules.length === 0 && rejected.length === 0) {
    return (
      <div className="flex flex-col gap-5">
        <PageHeader title="Decisions" />
        <EmptyState title={`${name} has no decision record and no rule`}>
          <p>
            The repository holds no file that records an architecture decision, and the configuration of this analysis names no architecture rule for it. So
            there is nothing to check the code against.
          </p>
          <p>
            A draft of a decision is derived from the history: every change is sorted first, and a model reads the ones that may hold an architecture decision, in batches per quarter, and the steps between snapshots in which the module graph changed.{" "}
            {coverage
              ? `${formatInt(coverage.sorted)} of ${formatInt(coverage.changes)} changes are sorted, and no draft was written.`
              : changepoints.length === 0
                ? "No draft was written for this repository."
                : "The export holds such steps, but no draft for them."}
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
  // Grouped by year, the oldest first as the list is by default. A year is a fold. In a year the reasoned and
  // reviewed decisions come first, and the guesses are a fold of their own.
  const shown = decisions.map((decision) => decision.note.id);
  const shownIds = new Set(shown);
  const years = [...new Set(decisions.map((decision) => decision.date.slice(0, 4) || "undated"))].sort();
  const ofYear = (year: string, guess: boolean) =>
    decisions.filter((decision) => (decision.date.slice(0, 4) || "undated") === year && (decision.tier === "guess") === guess).map((decision) => decision.note.id);
  const titles = new Map(every.map((decision) => [decision.note.id, decision]));
  const github = manifest?.github;
  const snapshots = manifest?.snapshots ?? [];
  const head = headSnapshot(manifest);
  const commit = head?.commit;

  // A violation is a module pair that breaks a rule at one snapshot. The detector states the true numbers per
  // rule and snapshot, because it writes only the largest pairs as findings.
  const perSnapshot: SnapshotCount[] = snapshots.map((snapshot) => {
    const cap = detectorCap(manifest, snapshot.frame, "rule_violation");
    const totals = rules.map((rule) => ruleTotals(rule, snapshot.frame, cap)).filter((entry) => entry !== null);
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
  const headUnchecked = Boolean(atHead && rules.length > 0 && atHead.unchecked === rules.length);
  const anyViolation = perSnapshot.some((entry) => entry.count > 0);
  const anyCapped = perSnapshot.some((entry) => entry.capped);
  const anyUnchecked = perSnapshot.some((entry) => entry.unchecked > 0);
  const cut = perSnapshot.filter((entry) => entry.written < entry.count);

  const ruleColumns: Column<RuleInfo>[] = [
    {
      id: "rule",
      header: "Rule",
      cell: (rule) => (
        <span className="flex min-w-56 flex-col items-start gap-0.5">
          <NoteLink repo={repo} id={rule.note.id} className="text-[13.5px] leading-snug font-medium">
            {rule.title}
          </NoteLink>
          <span className="text-xs text-faint">
            <span className="font-mono">{rule.ruleId}</span> · {RULE_TYPE[rule.type] ?? (rule.type || "unknown type")}
          </span>
          {rule.description ? <span className="max-w-[52ch] text-muted-foreground">{rule.description}</span> : null}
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
          <span className="flex flex-col items-start gap-0.5">
            <span>{RULE_ORIGIN[rule.origin] ?? rule.origin}</span>
            {rule.sourcePath ? (
              url ? (
                <a href={url} target="_blank" rel="noreferrer" className="font-mono text-xs whitespace-nowrap" title={rule.sourcePath}>
                  {file}
                </a>
              ) : (
                <span className="font-mono text-xs whitespace-nowrap text-muted-foreground" title={rule.sourcePath}>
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
      cell: (rule) => (rule.approximation ? <span className="block max-w-[44ch] text-muted-foreground">{rule.approximation}</span> : <span className="text-faint">checked as stated</span>),
    },
    {
      id: "violations",
      header: "Violations per snapshot",
      cell: (rule) => {
        const current = head ? rule.violations.filter((violation) => violation.frame === head.frame) : [];
        return (
          <span className="flex min-w-52 flex-col items-start gap-1.5">
            <span className="flex flex-wrap gap-x-3 gap-y-0.5 text-xs whitespace-nowrap tabular-nums">
              {snapshots.map((snapshot) => {
                const totals = ruleTotals(rule, snapshot.frame, detectorCap(manifest, snapshot.frame, "rule_violation"));
                if (!totals) return <span key={snapshot.frame} className="text-faint">{snapshot.label} not checked</span>;
                const title = `${countText(totals.pairs, totals.exact)} ${totals.pairs === 1 ? "violation" : "violations"} with ${totals.importsExact ? "" : "at least "}${plural(totals.imports, "import", "imports")} at ${snapshot.label} (${formatDate(snapshot.date)})`;
                return (
                  <span key={snapshot.frame} className={totals.pairs > 0 ? "text-destructive" : "text-muted-foreground"} title={title}>
                    {snapshot.label} <b className="font-semibold">{countText(totals.pairs, totals.exact)}</b>
                  </span>
                );
              })}
            </span>
            {current.length > 0 ? (
              <ul className="m-0 flex list-none flex-col gap-1 p-0">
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
        <span className="flex min-w-56 flex-col items-start gap-0.5">
          <NoteLink repo={repo} id={row.item.note.id} className="text-[13.5px] leading-snug font-medium" title={row.item.note.summary}>
            {row.item.title}
          </NoteLink>
          <span className="font-mono text-xs text-faint">{row.pair.label}</span>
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
          <span className="text-faint">none cited</span>
        ) : (
          <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
            {row.decisions.map((note) => {
              const isDerived = note.kind === "adr" && str(note.payload.origin) === "derived";
              return (
                <li key={note.id} className="flex flex-col items-start gap-0.5">
                  <NoteRef repo={repo} note={note} id={note.id} label={`${str(note.payload.adr_id, str(note.payload.rule_id))}: ${str(note.payload.title, note.summary)}`} bare />
                  {isDerived ? (
                    <Chip tone="llm" title="A reasoned guess written from the history">
                      draft, not confirmed
                    </Chip>
                  ) : (
                    <span className="text-xs text-muted-foreground">{note.kind === "rule" ? "rule" : str(note.payload.origin, "documented")}</span>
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
          <span className="block max-w-[26ch] text-muted-foreground">A signal. The decision is a draft, so this is not a violation.</span>
        ) : (
          <span className="block max-w-[26ch] text-muted-foreground">Runs against a stated goal.</span>
        ),
    },
    { id: "code", header: "Code", cell: (row) => <LocationList locations={row.item.locations} github={github} commit={row.pair.toCommit} max={1} /> },
  ];

  const violationsPanel =
    rules.length > 0 && perSnapshot.length > 0 ? (
      <Panel
        title="Rule violations per snapshot"
        description="Module pairs that break a rule"
        info="One violation per rule, source module and target module, as the detector rule_violation counts them at each key snapshot. Each count opens the findings of that snapshot, down to the import lines."
      >
        {(anyViolation || anyUnchecked) && first && last ? (
          <>
            <p className="text-[15px] font-medium">
              {anyUnchecked
                ? "Some rules were not checked. Counts cover the rules checked at each snapshot."
                : first === last ? `${plural(first.count, "rule violation", "rule violations")} at ${first.snapshot.label}.` : movement(first, last)}
            </p>
            <ol className="m-0 flex max-w-[860px] list-none flex-col gap-2 p-0">
              {perSnapshot.map((entry) => (
                <li key={entry.snapshot.frame} className="grid grid-cols-1 items-center gap-x-3 gap-y-0.5 sm:grid-cols-[160px_minmax(0,1fr)]">
                  <span className="flex justify-between gap-2.5 text-[13px] text-muted-foreground">
                    <span className="font-mono">{entry.snapshot.label}</span>
                    <span className="tabular-nums">{formatDate(entry.snapshot.date)}</span>
                  </span>
                  {/* Lane, number, imports. The number columns have a fixed width, so the lane is equally wide in every row. */}
                  <span className="grid min-w-0 grid-cols-[minmax(0,1fr)_96px_150px] items-center gap-2">
                    {/* the bar has a lane of its own, so its length is linear in the count */}
                    <span className="block h-3.5 min-w-0 overflow-hidden rounded-sm bg-muted">
                      {entry.count > 0 ? <i className="block h-full min-w-[3px] rounded-r-sm bg-chart-1" style={{ width: `${((entry.count / highest) * 100).toFixed(2)}%` }} /> : null}
                    </span>
                    {entry.unchecked === rules.length ? (
                      <span className="text-[13px] text-faint">not checked</span>
                    ) : (
                      <AppLink
                        href={findingsHref(repo, { snapshot: entry.snapshot.label, detector: "rule_violation" })}
                        className="text-[13px] font-semibold whitespace-nowrap tabular-nums"
                        title={`Open the rule violations at ${entry.snapshot.label}`}
                      >
                        {snapshotCountText(entry, rules.length)}
                      </AppLink>
                    )}
                    <span className="text-xs whitespace-nowrap text-muted-foreground">
                      {entry.count > 0 ? `${entry.importsExact ? "" : "at least "}${plural(entry.imports, "import", "imports")}` : ""}
                    </span>
                  </span>
                </li>
              ))}
            </ol>
            {cut.length > 0 || anyCapped ? (
              <p className="max-w-[96ch] text-xs text-muted-foreground">
                {cut.length > 0
                  ? `The detector writes only the largest violations of a rule as findings: ${cut.map((entry) => `${formatInt(entry.written)} of ${formatInt(entry.count)} at ${entry.snapshot.label}`).join(", ")}. The counts and the imports are the true numbers.`
                  : ""}
                {anyCapped
                  ? ` This export does not state the true numbers. The counts come from the ranking, and the detector writes only a limited number of findings per rule and snapshot (its cap), the largest first, so a count at the cap is a lower bound.`
                  : ""}
              </p>
            ) : null}
          </>
        ) : (
          <p className="text-[15px] font-medium">
            {rules.length === 1 ? "The rule has no violations" : `None of the ${rules.length} rules is violated`} at {perSnapshot.map((entry) => entry.snapshot.label).join(" or ")}.
          </p>
        )}
      </Panel>
    ) : null;

  const drafts = documented === 0 && decisions.length > 0;
  // Every tab stays server-rendered (none is lazy): anchors like #adr-<id> from other pages must resolve,
  // and the regression test reads the decision texts from the server HTML.
  const tabs: HashTab[] = [];
  if (decisions.length > 0 || rejected.length > 0) {
    const fold = "border-t border-border pt-3 [&>summary]:cursor-pointer [&>summary]:text-sm [&>summary]:font-semibold";
    tabs.push({
      value: "timeline",
      label: drafts ? "Drafts" : "Timeline",
      count: formatInt(decisions.length),
      content: (
        <Panel data-checky-target="timeline" title={drafts ? "Drafts derived from the history" : "Timeline"} description="When the team decided what, by year. Zoom the strip, search and sort the list.">
          {/* one strip for every decision of the page: the lanes are the groups below */}
          {decisions.length > 1 ? <DecisionStripFor repo={repo} decisions={decisions} links={links.filter((link) => shownIds.has(link.from) && shownIds.has(link.to))} /> : null}
          {decisions.length > 1 ? <DecisionListControls scope="decision-list" entries={shown.join(" ")} /> : null}
          <div id="decision-list" className="flex flex-col gap-4">
          {line.length === 0 ? <p className="text-[15px] font-medium">No decision is documented, confirmed or backed by a stated reason yet.</p> : null}
          {years.map((year) => {
            const reasoned = ofYear(year, false);
            const unreasoned = ofYear(year, true);
            return (
              <details key={year} id={`year-${year}`} open data-fold className="border-t border-border pt-3 first:border-t-0 first:pt-0 [&>summary]:cursor-pointer [&>summary]:text-sm [&>summary]:font-semibold [&[open]>summary]:mb-3">
                <summary>
                  {year}{" "}
                  <span className="font-normal text-muted-foreground">
                    {plural(reasoned.length, "decision", "decisions")} stated, confirmed or with a stated reason
                    {unreasoned.length > 0 ? `, ${plural(unreasoned.length, "guess", "guesses")}` : ""}
                  </span>
                </summary>
                {reasoned.length > 0 ? <AdrTimeline repo={repo} notes={reasoned} review={reviewer} linkable={shown} strip={false} /> : null}
                {unreasoned.length > 0 ? (
                  <details data-fold className="mt-3 [&>summary]:cursor-pointer [&>summary]:text-[13px] [&>summary]:font-medium">
                    <summary>
                      {plural(unreasoned.length, "guess", "guesses")} of {year}: drafts for which no pull request or issue states a reason
                    </summary>
                    <p className="my-2 max-w-[96ch] text-[13px] text-muted-foreground">
                      The history shows that something changed, not why. A reviewer who knows the reason can confirm such a draft and add it.
                    </p>
                    <AdrTimeline repo={repo} notes={unreasoned} review={reviewer} linkable={shown} strip={false} />
                  </details>
                ) : null}
              </details>
            );
          })}
          {restated.length > 0 ? (
            <details className={fold} id="restated" open>
              <summary>{plural(restated.length, "draft restates", "drafts restate")} another decision and {restated.length === 1 ? "is" : "are"} folded into it</summary>
              <p className="my-2 max-w-[96ch] text-[13px] text-muted-foreground">
                The same choice came from two occasions, or the team wrote it down. The decision model found the pair. The older decision stays in the list above.
              </p>
              <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-[13px]">
                {restated.map((decision) => (
                  <li key={decision.note.id} id={`adr-${decision.note.id}`} className="scroll-mt-24">
                    <span className="font-mono text-xs">{decision.adrId}</span> <NoteLink repo={repo} id={decision.note.id}>{decision.title}</NoteLink>
                    <span className="text-muted-foreground"> restates </span>
                    <AppLink href={`#adr-${decision.restates}`}>{titles.get(decision.restates ?? "")?.title ?? "another decision"}</AppLink>
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
          </div>
          {rejected.length > 0 ? (
            <details className={fold} id="rejected">
              <summary>Rejected: {rejected.length}</summary>
              <ul className="m-0 mt-3 flex list-none flex-col gap-3.5 p-0 text-[13px]">
                {rejected.map((entry) => (
                  <li key={entry.note.id} className="flex flex-col gap-1">
                    <div>
                      <span className="font-mono text-xs">{entry.adrId}</span> <b>{entry.title}</b>{" "}
                      {entry.date ? <span className="text-muted-foreground">({entry.date})</span> : null}
                    </div>
                    <div className="text-muted-foreground">
                      Rejected{entry.review.ground === "not_architecture" ? " as no architecture topic" : ""} by <b>{entry.review.reviewer}</b> on {entry.review.at.slice(0, 10)}
                      {entry.review.comment ? `: ${entry.review.comment}` : "."}
                    </div>
                    {entry.decision ? <div>{entry.decision}</div> : null}
                    {reviewer ? <ReviewForm repo={repo} adrId={entry.adrId} reviewed rejected stamp={`rejected:${entry.review.at}`} /> : null}
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
        </Panel>
      ),
    });
  }
  if (rules.length > 0) {
    tabs.push({
      value: "rules",
      label: "Rules",
      count: formatInt(rules.length),
      content: (
        <Panel title="Rules" description="What the repository states about its own structure" flush>
          <DataTable className="min-w-[900px]" columns={ruleColumns} rows={rules} rowKey={(rule) => rule.note.id} empty="The export holds no rule." />
        </Panel>
      ),
    });
  }
  if (against.length > 0) {
    tabs.push({
      value: "against",
      label: "Drift against decisions",
      count: formatInt(against.length),
      content: (
        <Panel
          title="Drift against decisions"
          description="Against the goal, or against a derived decision"
          info="Verdicts of the decision model on drift items: a change that runs against a stated goal, or against a decision derived from the history. Against a derived decision it is a signal only."
          flush
        >
          <DataTable columns={againstColumns} rows={against} rowKey={(row) => row.item.note.id} empty="No drift item runs against a decision." />
        </Panel>
      ),
    });
  }
  if (violationsPanel) tabs.push({ value: "violations", label: "Violations per snapshot", content: violationsPanel });

  return (
    <div className="flex flex-col gap-5">
      <PageHeader title="Decisions" description="Architecture decisions and rules, and what the code does against them." />

      {waiting.pending > 0 ? (
        <Alert variant="warning" role="status" className="max-w-[96ch]" id="reviews-waiting">
          <AlertTitle>
            {waiting.pending === 1 ? "1 reviewed decision is" : `${formatInt(waiting.pending)} reviewed decisions are`} not applied to the rest of the analysis yet.
          </AlertTitle>
          <AlertDescription>
            <p className="m-0">
              The verdicts are recorded and the decisions below show them{waiting.since ? `, the oldest since ${formatDate(waiting.since)}` : ""}. Rule checks, drift
              verdicts, judgments and topics still stand on the decisions as they were before. They follow with the next run of the analysis
              {reviewer ? ", or when you start it here. That takes a few minutes and calls models." : "."}
            </p>
            {reviewer ? <ApplyReviews repo={repo} running={applyingReviews(repo)} /> : null}
          </AlertDescription>
        </Alert>
      ) : null}

      {documented === 0 ? (
        <Alert variant="info" role="note" className="max-w-[96ch]">
          <AlertTitle>{name} has no decision records in its repository.</AlertTitle>
          <AlertDescription>
            {decisions.length > 0
              ? `The ${decisions.length === 1 ? "decision" : `${decisions.length} decisions`} below ${decisions.length === 1 ? "is a draft" : "are drafts"} that a model derived from the history: from the changes that may hold an architecture decision, and from the steps between snapshots in which the module graph changed. A draft causes no rule violation until a reviewer confirms it. Drift against a draft counts as a signal only.`
              : "No draft was derived from its history either. The rules below are what the repository states about its own structure."}
          </AlertDescription>
        </Alert>
      ) : null}

      <Tiles
        items={[
          { label: "Documented", value: formatInt(documented), hint: "files in the repository" },
          {
            label: "Derived drafts",
            value: formatInt(derived),
            hint: `${formatInt(guesses.length)} without a stated reason, ${formatInt(confirmed)} confirmed, ${formatInt(rejected.length)} rejected`,
            info: "Written by a model from the history: from the changes a first sort passes on as possible architecture decisions, in batches per quarter, and from the steps between snapshots in which the module graph changed.",
          },
          { label: "Rules", value: formatInt(rules.length), hint: "checked per snapshot" },
          {
            label: `Violations at ${head?.label ?? "head"}`,
            value: headUnchecked ? "n/a" : atHead && rules.length ? snapshotCountText(atHead, rules.length) : "0",
            hint: headUnchecked
              ? "not checked"
              : first && last && first !== last
                ? `${snapshotCountText(first, rules.length)} at ${first.snapshot.label}`
                : "rules and documented decisions",
          },
          {
            label: "Drift against decisions",
            value: formatInt(against.length),
            hint: (() => {
              const signals = against.filter((row) => row.verdict.againstDerivedAdr).length;
              return signals === 0 ? "no signals" : `${formatInt(signals)} ${signals === 1 ? "signal" : "signals"} only`;
            })(),
            info: "A signal is drift against a decision that a model derived from the history: worth a look, not a violation.",
          },
        ]}
      />

      {coverage ? (
        <Panel
          title="What was checked"
          description="Every change is sorted once, and a model reads the ones that may hold an architecture decision"
          info="A change is a pull request or a lone commit. A decision model sorts each one from its title and the start of its text. A larger model reads what may be an architecture decision and writes a draft only when the choice is about structure, technology, a convention or a property of the whole system. A feature or product decision gets no draft and is counted here."
        >
          <p className="max-w-[110ch] text-[15px] font-medium">
            {formatInt(coverage.sorted)} of {formatInt(coverage.changes)} changes{coverage.since ? ` since ${coverage.since}` : ""} checked: {plural(Math.max(0, coverage.decisions - restated.length), "architecture decision", "architecture decisions")} from{" "}
            {plural(coverage.architecture, "change", "changes")}, {plural(coverage.feature, "feature or product decision", "feature or product decisions")}, {formatInt(coverage.none)} without a decision.
            {coverage.waiting > 0 ? ` ${plural(coverage.waiting, "change still waits", "changes still wait")} for the model: the record is not complete yet.` : ""}
          </p>
          <p className="max-w-[110ch] text-[13px] text-muted-foreground">
            {coverage.steps > 0 ? `${formatInt(coverage.stepsAsked)} of ${plural(coverage.steps, "step", "steps")} between snapshots with a changed module graph ${coverage.stepsAsked === 1 ? "is" : "are"} read. ` : "No closed step between snapshots has a changed module graph yet, so every draft rests on the text of pull requests. "}
            {coverage.notArchitecture > 0 ? `A reviewer rejected ${plural(coverage.notArchitecture, "draft", "drafts")} as no architecture topic. ` : ""}
            {restated.length > 0 ? `${plural(restated.length, "draft restates", "drafts restate")} another decision and ${restated.length === 1 ? "is" : "are"} not counted twice.` : ""}
          </p>
          <ul className="m-0 flex list-none flex-wrap gap-x-5 gap-y-1 p-0 font-mono text-xs tabular-nums text-muted-foreground">
            {coverage.years.map((row) => (
              <li key={row.year} title={`${row.year}: ${formatInt(row.sorted)} of ${formatInt(row.changes)} changes sorted, ${formatInt(row.architecture)} behind a decision, ${formatInt(row.feature)} feature or product decisions, ${formatInt(row.waiting)} waiting`}>
                <b className="font-semibold text-foreground">{row.year}</b> {formatInt(row.changes)} changes, {row.waiting > 0 || row.sorted < row.changes ? `${formatInt(row.waiting + row.changes - row.sorted)} not read yet` : "all read"}
              </li>
            ))}
          </ul>
        </Panel>
      ) : null}

      <HashTabs label="Decisions" tabs={tabs} defaultValue={tabs[0]?.value} />
    </div>
  );
}
