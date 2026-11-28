import "server-only";

import { getNoteIndex, getNotes, getRelations } from "./board";
import { str, strList } from "./payload";
import type { Note, RelationType } from "./types";

// Decisions (kind adr), rules (kind rule) and the findings that violate them.

export type DecisionOrigin = "documented" | "derived" | "confirmed";

/**
 * The most findings one detector writes per snapshot, and detector.rules per rule: the strongest first.
 * This is the default of the limit max_candidates_per_detector in src/checky/config.py. The export does
 * not state the limit or how many findings were dropped, so a count at this number is a lower bound.
 */
export const CANDIDATE_CAP = 40;

/** "40 or more" for a count at the cap, else the number. */
export function cappedCount(count: number): string {
  return count >= CANDIDATE_CAP ? `${count} or more` : String(count);
}

export interface DecisionLink {
  from: string;
  to: string;
  type: "supersedes" | "patches" | "relates_to";
  confidence: number | null;
}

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
  /** Notes a derived decision was written from: pull requests, changes, changepoints. */
  sources: Note[];
  /** Source ids that the export does not hold. */
  missingSources: number;
  path: string;
  model: string;
}

const LINK_TYPES: ReadonlySet<RelationType> = new Set<RelationType>(["supersedes", "patches", "relates_to"]);

function origin(value: unknown): DecisionOrigin {
  return value === "derived" || value === "confirmed" ? value : "documented";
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
    sources,
    missingSources: sourceIds.length - sources.length,
    path: str(payload.path),
    model: str(payload.model),
  };
}

/**
 * Decisions in the order of their date, with the relations between them.
 * With ids, only these decisions are returned, still ordered by date.
 */
export async function loadDecisions(repo: string, ids?: readonly string[]): Promise<{ decisions: Decision[]; links: DecisionLink[] }> {
  const [notes, index, relations] = await Promise.all([getNotes(repo, "adr"), getNoteIndex(repo), getRelations(repo)]);
  const wanted = ids && ids.length > 0 ? new Set(ids) : null;
  const decisions = notes
    .filter((note) => wanted === null || wanted.has(note.id))
    .map((note) => toDecision(note, index))
    .sort((a, b) => a.date.localeCompare(b.date) || a.adrId.localeCompare(b.adrId));

  const shown = new Set(decisions.map((decision) => decision.note.id));
  const links: DecisionLink[] = [];
  const seen = new Set<string>();
  for (const decision of decisions) {
    for (const relation of relations.outgoing(decision.note.id)) {
      if (!LINK_TYPES.has(relation.type) || !shown.has(relation.to)) continue;
      const key = `${relation.from}|${relation.to}|${relation.type}`;
      if (seen.has(key)) continue;
      seen.add(key);
      links.push({ from: relation.from, to: relation.to, type: relation.type as DecisionLink["type"], confidence: relation.confidence });
    }
  }
  links.sort((a, b) => a.from.localeCompare(b.from) || a.to.localeCompare(b.to) || a.type.localeCompare(b.type));
  return { decisions, links };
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
  violations: Violation[];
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

function rankOf(violation: Violation): number {
  const rank = violation.ranked?.payload.rank;
  return typeof rank === "number" ? rank : Number.MAX_SAFE_INTEGER;
}

export async function loadRules(repo: string): Promise<RuleInfo[]> {
  const [notes, violations] = await Promise.all([getNotes(repo, "rule"), violationsByTarget(repo)]);
  return notes
    .map((note) => ({
      note,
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
