import "server-only";

import { getManifest, getNoteIndex, getNotes, getRelations } from "./board";
import { num, rec, recList, str, strList } from "./payload";
import type { Note, RelationType } from "./types";

// Decisions (kind adr), rules (kind rule) and the findings that violate them.

export type DecisionOrigin = "documented" | "derived" | "confirmed";

/**
 * The most findings one detector writes per snapshot, and detector.rules per rule: the strongest first.
 * This is the default of the limit max_candidates_per_detector in src/checky/config.py. The export does
 * not state the limit. detector.rules states the true numbers of a rule (see ruleTotals). For the other
 * detectors a count at this number is a lower bound.
 */
export const CANDIDATE_CAP = 40;

export interface DecisionLink {
  from: string;
  to: string;
  type: "supersedes" | "patches" | "relates_to";
  confidence: number | null;
  /** The newer decision restates the older one: relate.adr writes this as relates_to with the selector "same decision". */
  same: boolean;
}

/** What a human said about a derived decision (kind adr.review, written by "checky review"). */
export interface Review {
  verdict: string;
  reviewer: string;
  /** When the verdict was given, ISO. */
  at: string;
  comment: string;
  /** Rejected only: "not_architecture" when the reviewer says it is a feature or product decision. */
  ground: string;
}

/**
 * How far a decision can be trusted. reviewed: a file in the repository states it, or a human confirmed it.
 * reasoned: a draft whose reason a pull request or issue states. guess: a draft without a stated reason.
 */
export type Tier = "reviewed" | "reasoned" | "guess";

export interface Decision {
  note: Note;
  adrId: string;
  title: string;
  origin: DecisionOrigin;
  /** accepted, superseded or proposed. */
  status: string;
  /** Date of the decision, "YYYY-MM-DD" where known. */
  date: string;
  context: string;
  decision: string;
  consequences: string;
  /** Derived only: the reason a change states, and the options it discusses. Empty when the history states none. */
  reason: string;
  alternatives: string;
  /** Derived only: how much the draft rests on, 0.4 to 1, computed from its sources. */
  confidence: number | null;
  tier: Tier;
  /** Derived only: structure, technology, convention or cross-cutting, and one sentence why. */
  kind: string;
  kindReason: string;
  /** Derived only: the kind is "structure" and no change of the module graph was measured for its changes. */
  kindUnsure: boolean;
  /** Id of the older decision this draft restates, when relate.adr found one. A page folds it into that one. */
  restates: string | null;
  /** Confirmed only: the verdict, and the reason and alternatives in the words of the reviewer. */
  review: Review | null;
  reviewerReason: string;
  reviewerAlternatives: string;
  /** Documented only: the last snapshot that holds the file, when the head has none. */
  removedAfter: string;
  /** Notes a derived decision was written from: pull requests, changes, changepoints. */
  sources: Note[];
  /** Source ids that the export does not hold. */
  missingSources: number;
  /** Ids of the sources the decision names for its reason. */
  reasonSourceIds: string[];
  path: string;
  model: string;
}

const SAME_DECISION = "same decision";
const LINK_TYPES: ReadonlySet<RelationType> = new Set<RelationType>(["supersedes", "patches", "relates_to"]);

function origin(value: unknown): DecisionOrigin {
  return value === "derived" || value === "confirmed" ? value : "documented";
}

function toReview(value: unknown): Review | null {
  const entry = rec(value);
  if (!entry || !str(entry.verdict)) return null;
  return { verdict: str(entry.verdict), reviewer: str(entry.reviewer), at: str(entry.at), comment: str(entry.comment), ground: str(entry.ground) };
}

function toDecision(note: Note, index: Map<string, Note>): Decision {
  const payload = note.payload;
  const sourceIds = strList(payload.sources);
  const sources = sourceIds.map((id) => index.get(id)).filter((entry): entry is Note => entry !== undefined);
  return {
    note,
    adrId: str(payload.adr_id) || note.id,
    title: str(payload.title) || note.summary || "Decision without a title",
    origin: origin(payload.origin),
    status: str(payload.adr_status, "accepted"),
    date: (str(payload.date) || note.valid_from).slice(0, 10),
    context: str(payload.context),
    decision: str(payload.decision),
    consequences: str(payload.consequences),
    reason: str(payload.reason),
    alternatives: str(payload.alternatives),
    confidence: note.confidence ?? null,
    tier: origin(payload.origin) !== "derived" ? "reviewed" : str(payload.reason) ? "reasoned" : "guess",
    kind: str(payload.kind),
    kindReason: str(payload.kind_reason),
    kindUnsure: payload.kind_unsure === true,
    restates: null,
    review: toReview(payload.review),
    reviewerReason: str(payload.reviewer_reason),
    reviewerAlternatives: str(payload.reviewer_alternatives),
    removedAfter: str(payload.removed_after),
    sources,
    missingSources: sourceIds.length - sources.length,
    reasonSourceIds: strList(payload.reason_sources),
    path: str(payload.path),
    model: str(payload.model),
  };
}

export interface DecisionBounds {
  scope?: string;
  asOf?: string;
}

/**
 * Decisions in date order, with relations between the decisions shown.
 * linkable: ids of decisions a page shows elsewhere. A relation between a shown decision and one of them is
 * kept, and "others" holds those decisions, so the relation can name its other end.
 */
export async function loadDecisions(
  repo: string, ids?: readonly string[], bounds?: DecisionBounds, linkable?: readonly string[],
): Promise<{ decisions: Decision[]; links: DecisionLink[]; hasNamedDecision: boolean; others: Decision[] }> {
  const [notes, index, relations] = await Promise.all([getNotes(repo, "adr"), getNoteIndex(repo), getRelations(repo)]);
  const wanted = ids || bounds ? new Set(ids) : null;
  const { scope, asOf } = bounds ?? {};
  const cutoff = asOf ? Date.parse(asOf.length === 10 ? `${asOf}T23:59:59.999Z` : asOf) : null;
  const decisions = notes
    .filter((note) => wanted === null || wanted.has(note.id))
    .filter((note) => !scope || note.subject.some(({ type, ref }) => `${type}:${ref}` === scope))
    .filter((note) => cutoff === null || Date.parse(note.valid_from) <= cutoff)
    .map((note) => toDecision(note, index))
    .sort((a, b) => a.date.localeCompare(b.date) || a.adrId.localeCompare(b.adrId));

  const shown = new Set(decisions.map((decision) => decision.note.id));
  const elsewhere = new Set((linkable ?? []).filter((id) => !shown.has(id)));
  const others = notes.filter((note) => elsewhere.has(note.id)).map((note) => toDecision(note, index));
  const links: DecisionLink[] = [];
  const seen = new Set<string>();
  for (const decision of [...decisions, ...others]) {
    for (const relation of relations.outgoing(decision.note.id)) {
      if (!LINK_TYPES.has(relation.type)) continue;
      // both ends are decisions of the page, and at least one of them is shown here
      const known = shown.has(relation.to) || elsewhere.has(relation.to);
      if (!known || !(shown.has(relation.from) || shown.has(relation.to))) continue;
      const key = `${relation.from}|${relation.to}|${relation.type}`;
      if (seen.has(key)) continue;
      seen.add(key);
      links.push({ from: relation.from, to: relation.to, type: relation.type as DecisionLink["type"], confidence: relation.confidence, same: relation.selector === SAME_DECISION });
    }
  }
  // a draft that restates another decision names it, so a page can fold the two into one entry
  const all = new Map(notes.map((note) => [note.id, note]));
  // relate.adr writes the relation from the newer decision to the older one. A draft is folded into the other
  // end, whichever is newer: into the older decision, or into a newer record that is no draft.
  const isDraft = (id: string) => str(all.get(id)?.payload.origin) === "derived";
  const target = new Map<string, string>();
  for (const note of notes) {
    for (const relation of relations.outgoing(note.id)) {
      if (relation.type !== "relates_to" || relation.selector !== SAME_DECISION || !all.has(relation.to)) continue;
      if (isDraft(relation.from)) {
        if (!target.has(relation.from)) target.set(relation.from, relation.to);
      } else if (isDraft(relation.to) && !target.has(relation.to)) target.set(relation.to, relation.from);
    }
  }
  for (const decision of decisions) {
    // follow a chain to the decision that is shown: a draft may restate a draft that restates a third
    let end = target.get(decision.note.id);
    const seen = new Set([decision.note.id]);
    while (end !== undefined && target.has(end) && !seen.has(end)) {
      seen.add(end);
      end = target.get(end);
    }
    if (end !== undefined && !seen.has(end)) decision.restates = end;
  }
  links.sort((a, b) => a.from.localeCompare(b.from) || a.to.localeCompare(b.to) || a.type.localeCompare(b.type));
  const hasNamedDecision = ids?.some((id) => index.get(id)?.kind === "adr") ?? false;
  return { decisions, links, hasNamedDecision, others };
}

/** How far the record of derived decisions is, counted in changes (kind adr.coverage, written by adr.retro). */
export interface Coverage {
  note: Note;
  changes: number;
  sorted: number;
  /** Changes a larger model read, and the ones that still wait for it. */
  read: number;
  waiting: number;
  /** Changes a derived decision cites, feature or product decisions, and changes without a decision. */
  architecture: number;
  feature: number;
  none: number;
  decisions: number;
  /** Drafts a human rejected as no architecture topic. */
  notArchitecture: number;
  /** Per year, oldest first. */
  years: Array<{ year: string; changes: number; sorted: number; waiting: number; architecture: number; feature: number }>;
  /** The steps between snapshots with a changed module graph: read, and not read yet. */
  stepsAsked: number;
  steps: number;
  since: string;
}

export async function loadCoverage(repo: string): Promise<Coverage | null> {
  const note = (await getNotes(repo, "adr.coverage"))[0];
  if (!note) return null;
  const payload = note.payload;
  const years = new Map<string, Coverage["years"][number]>();
  for (const period of recList(payload.periods)) {
    const year = str(period.period).slice(0, 4);
    const row = years.get(year) ?? { year, changes: 0, sorted: 0, waiting: 0, architecture: 0, feature: 0 };
    for (const key of ["changes", "sorted", "waiting", "architecture", "feature"] as const) row[key] += num(period[key]) ?? 0;
    years.set(year, row);
  }
  const steps = recList(payload.steps);
  return {
    note,
    changes: num(payload.changes) ?? 0,
    sorted: num(payload.sorted) ?? 0,
    read: num(payload.read) ?? 0,
    waiting: num(payload.waiting) ?? 0,
    architecture: num(payload.architecture) ?? 0,
    feature: num(payload.feature) ?? 0,
    none: num(payload.none) ?? 0,
    decisions: num(payload.decisions) ?? 0,
    notArchitecture: num(payload.not_architecture) ?? 0,
    years: [...years.values()].sort((a, b) => a.year.localeCompare(b.year)),
    stepsAsked: steps.filter((step) => step.asked === true).length,
    steps: steps.length,
    since: str(payload.since).slice(0, 10),
  };
}

/** A derived decision a human rejected. It has no adr note any more: the review holds its text. */
export interface Rejected {
  note: Note;
  adrId: string;
  title: string;
  decision: string;
  date: string;
  review: Review;
}

/** The rejected decisions, newest verdict first. */
export async function loadRejected(repo: string): Promise<Rejected[]> {
  const reviews = await getNotes(repo, "adr.review");
  const rejected: Rejected[] = [];
  for (const note of reviews) {
    const review = toReview(note.payload);
    if (!review || note.payload.in_force !== true || review.verdict !== "rejected") continue;
    const draft = rec(note.payload.draft) ?? {};
    rejected.push({ note, adrId: str(note.payload.adr_id), title: str(draft.title) || str(note.payload.adr_id), decision: str(draft.decision), date: str(draft.date).slice(0, 10), review });
  }
  return rejected.sort((a, b) => b.review.at.localeCompare(a.review.at) || a.adrId.localeCompare(b.adrId));
}

export interface Violation {
  /** The finding.candidate note of the detector "rule_violation". */
  finding: Note;
  /** The ranked note of the same finding, when the ranking ran. */
  ranked: Note | null;
  title: string;
  /** Frame key of the snapshot the finding was measured at. */
  frame: string;
}

export interface RuleInfo {
  note: Note;
  ruleId: string;
  title: string;
  type: string;
  description: string;
  origin: string;
  sourcePath: string;
  approximation: string;
  /** The findings of the rule in the export. The detector caps them: read counts with ruleTotals. */
  violations: Violation[];
  /** The totals the detector states, by frame key of the snapshot. */
  checks: Map<string, RuleTotals>;
  /** Ranked findings of the rule by frame key. The ranking is exported in full, also where the detail of a finding is not. */
  ranked: Map<string, number>;
  legacyCounts: boolean;
}

/**
 * Rule violations per violated note, at every snapshot of the export. A violation is a finding.candidate
 * of the detector "rule_violation" with a "violates" relation to a rule or a decision. A finding belongs
 * to one snapshot, so the same broken rule gives one violation per snapshot: count them per frame.
 */
export async function violationsByTarget(repo: string): Promise<Map<string, Violation[]>> {
  const [findings, ranked, relations] = await Promise.all([
    getNotes(repo, "finding.candidate"),
    getNotes(repo, "finding.ranked"),
    getRelations(repo),
  ]);
  const rankedByFinding = new Map<string, Note>();
  for (const note of ranked) {
    const finding = str(note.payload.finding);
    if (finding) rankedByFinding.set(finding, note);
  }
  const result = new Map<string, Violation[]>();
  for (const finding of findings) {
    if (str(finding.payload.detector) !== "rule_violation") continue;
    for (const relation of relations.outgoing(finding.id)) {
      if (relation.type !== "violates") continue;
      const entry: Violation = {
        finding,
        ranked: rankedByFinding.get(finding.id) ?? null,
        title: str(finding.payload.title) || finding.summary || finding.id,
        frame: finding.frame,
      };
      const known = result.get(relation.to);
      if (known) known.push(entry);
      else result.set(relation.to, [entry]);
    }
  }
  for (const entries of result.values()) {
    entries.sort((a, b) => rankOf(a) - rankOf(b) || a.finding.id.localeCompare(b.finding.id));
  }
  return result;
}

/** The numbers of one rule at one snapshot. */
export interface RuleTotals {
  /** Module pairs that break the rule. Each pair is one violation. */
  pairs: number;
  /** Violating imports behind these pairs. */
  imports: number;
  /** Findings the detector wrote. Fewer than the pairs when its cap cut the list. */
  written: number;
  /** False when the count of pairs is only a lower bound: the export states no totals and the ranking reaches the cap. */
  exact: boolean;
  /** False when the imports are only a lower bound: the export states no totals and lacks the detail of some findings. */
  importsExact: boolean;
}

/**
 * The true numbers of a rule at one snapshot. detector.rules writes at most max_candidates_per_detector
 * findings per rule and snapshot, and one rule.check note with the totals: read them from there.
 * A legacy export falls back to the ranking, which holds every finding the detector wrote,
 * also where the export keeps the detail of only the first ones. Below the cap that count is exact, at
 * the cap a lower bound. The imports are then a lower bound when a finding of the ranking has no detail.
 */
export function ruleTotals(rule: RuleInfo, frame: string): RuleTotals | null {
  const stated = rule.checks.get(frame);
  if (stated) return stated;
  if (!rule.legacyCounts) return null;
  const found = rule.violations.filter((violation) => violation.frame === frame);
  const pairs = Math.max(found.length, rule.ranked.get(frame) ?? 0);
  const imports = found.reduce((sum, violation) => sum + (num(rec(violation.finding.payload.measures).edges) ?? 0), 0);
  return { pairs, imports, written: pairs, exact: pairs < CANDIDATE_CAP, importsExact: pairs < CANDIDATE_CAP && found.length === pairs };
}

/**
 * Ranked findings of detector.rules per rule id and frame key. Their finding_key is
 * "rule_violation:<rule id>|<source module>|<target module>".
 */
async function rankedByRule(repo: string): Promise<Map<string, Map<string, number>>> {
  const result = new Map<string, Map<string, number>>();
  for (const note of await getNotes(repo, "finding.ranked")) {
    const key = str(note.payload.finding_key);
    if (!key.startsWith("rule_violation:")) continue;
    const ruleId = key.slice("rule_violation:".length).split("|")[0] ?? "";
    const frames = result.get(ruleId) ?? new Map<string, number>();
    frames.set(note.frame, (frames.get(note.frame) ?? 0) + 1);
    result.set(ruleId, frames);
  }
  return result;
}

/** The rule.check notes of the export: rule id, then frame key. */
async function ruleChecks(repo: string): Promise<Map<string, Map<string, RuleTotals>>> {
  const result = new Map<string, Map<string, RuleTotals>>();
  for (const note of await getNotes(repo, "rule.check")) {
    const pairs = num(note.payload.module_pairs);
    const imports = num(note.payload.violations);
    const ruleId = str(note.payload.rule_id);
    if (!ruleId || pairs === null || imports === null) continue;
    const frames = result.get(ruleId) ?? new Map<string, RuleTotals>();
    frames.set(note.frame, { pairs, imports, written: num(note.payload.findings_written) ?? pairs, exact: true, importsExact: true });
    result.set(ruleId, frames);
  }
  return result;
}

function rankOf(violation: Violation): number {
  const rank = violation.ranked?.payload.rank;
  return typeof rank === "number" ? rank : Number.MAX_SAFE_INTEGER;
}

export async function loadRules(repo: string): Promise<RuleInfo[]> {
  const [notes, violations, checks, ranked, manifest] = await Promise.all([
    getNotes(repo, "rule"),
    violationsByTarget(repo),
    ruleChecks(repo),
    rankedByRule(repo),
    getManifest(repo),
  ]);
  // Rule checks first appeared in detector.rules 1.1.0.
  const ruleRuns = manifest?.runs.filter((run) => run.thinker === "detector.rules") ?? [];
  const legacyCounts = checks.size === 0 && ruleRuns.length > 0 &&
    ruleRuns.every((run) => run.version.startsWith("1.0."));
  return notes
    .map((note) => ({
      note,
      legacyCounts,
      checks: checks.get(str(note.payload.rule_id)) ?? new Map<string, RuleTotals>(),
      ranked: ranked.get(str(note.payload.rule_id)) ?? new Map<string, number>(),
      ruleId: str(note.payload.rule_id) || note.id,
      title: str(note.payload.title) || note.summary || "Rule without a title",
      type: str(note.payload.type),
      description: str(note.payload.description),
      origin: str(note.payload.origin, "documented"),
      sourcePath: str(note.payload.source_path),
      approximation: str(note.payload.approximation),
      violations: violations.get(note.id) ?? [],
    }))
    .sort((a, b) => a.ruleId.localeCompare(b.ruleId));
}
