// Shapes of the JSON files written by the Python exporter into results/.
// This file holds types only, so client components can import it too.

export type Level = 0 | 1 | 2 | 3 | 4;

export type NoteStatus = "proposed" | "active" | "stale" | "superseded" | "rejected";

export type TimeModel = "event" | "state" | "decision";

export type RelationType =
  | "derived_from"
  | "evidence"
  | "supersedes"
  | "patches"
  | "violates"
  | "relates_to"
  | "answers";

export type ThinkerType = "deterministic" | "decision_model" | "llm" | "feeder";

export interface Subject {
  type: string;
  ref: string;
}

export interface Locator {
  commit?: string | null;
  path?: string | null;
  start?: number | null;
  end?: number | null;
  url?: string | null;
}

export type Payload = Record<string, unknown>;

export interface Note {
  id: string;
  kind: string;
  schema_version: number;
  level: Level;
  summary: string;
  subject: Subject[];
  time_model: TimeModel;
  valid_from: string;
  valid_to: string | null;
  recorded_at: string;
  status: NoteStatus;
  confidence: number | null;
  payload: Payload;
  locator: Locator | null;
  frame: string;
  finding_key: string | null;
  thinker: string;
  has_attachment: boolean;
  /** False for a replaced note that the export keeps only because a current note still points to it. */
  current: boolean;
  /** True for a note of a light snapshot that is exported without its payload, so a trace can pass through it. */
  payload_omitted: boolean;
  /** Sources the exporter left out because there are too many: kind to count. */
  omitted_sources: Record<string, number> | null;
}

export interface Relation {
  from: string;
  to: string;
  type: RelationType;
  selector: string;
  confidence: number | null;
}

export interface RepoRef {
  name: string;
  display_name: string;
  github: string;
}

export interface IdleThinker {
  thinker: string;
  type: ThinkerType;
  frame: string;
  missing: { kind: string; writers: { thinker: string; ran: boolean }[] }[];
}

export interface Snapshot {
  label: string;
  commit: string;
  date: string;
  frame: string;
  /** False for a light snapshot (a quarter start): metrics only. */
  key?: boolean;
}

export interface Pair {
  label: string;
  from: string;
  to: string;
  frame: string;
  key?: boolean;
}

export interface Run {
  thinker: string;
  version: string;
  type: ThinkerType;
  /** Label of the frame, for example "head". */
  frame: string;
  /** Key of the frame, for example "snap:<sha12>". Empty when the export does not state it. */
  frame_key: string;
  status: string;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  model: string | null;
  notes: number;
  rejected: number;
  /** First line of the error of a failed run. */
  error: string | null;
  /** What the write gate refused in this run, at most the first 20. */
  rejections: Rejection[];
  /** False for a run that a later run of the same thinker and frame replaced. */
  current: boolean;
}

/** A note or relation the write gate refused, from the run record. */
export interface Rejection {
  what: string;
  reason: string;
  kind: string;
  summary: string;
}

export interface UsageSlice {
  input_tokens?: number;
  output_tokens?: number;
  cost_usd?: number;
}

export interface Usage {
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  by_thinker: Record<string, UsageSlice>;
  by_model: Record<string, UsageSlice>;
}

export interface Manifest {
  repo: string;
  display_name: string;
  github: string;
  default_ref: string;
  /** The most findings a detector writes per snapshot. A detector at this count may have found more. null: not stated. */
  detector_cap: number | null;
  /** The cap per snapshot frame and detector that the findings there were written under (docs/adr/0246). null: unknown. */
  detector_caps: Record<string, Record<string, number | null>> | null;
  /** Thinkers of the catalogue that never ran on this board, with the needed kinds that no note has. */
  idle: IdleThinker[];
  generated_at: string;
  /** Key snapshots and pairs: the ones with full detail, which views switch between. */
  snapshots: Snapshot[];
  pairs: Pair[];
  /** All snapshots and pairs, light ones included (metrics and drift over time). */
  all_snapshots: Snapshot[];
  all_pairs: Pair[];
  /** Exported notes per kind. */
  kinds: Record<string, number>;
  /** Notes per kind on the whole board, including kinds that are not exported. */
  board_kinds: Record<string, number>;
  /** Current drift items before detail limits, by pair frame and item type or direction. */
  drift_totals: Record<string, Record<string, number>> | null;
  drift_directions: Record<string, Record<string, number>> | null;
  runs: Run[];
  /** Everything ever spent on the board, with replaced runs and failed attempts. */
  usage: Usage;
  /** What the runs cost whose output is shown. null when the export does not state it. */
  usage_analysis: { input_tokens: number; output_tokens: number; cost_usd: number; runs: number } | null;
  resolution: Record<string, unknown>;
}

/** One note reached while walking the relations, with the edges that led to it. */
export interface TraceStep {
  id: string;
  /** null when a relation points to a note that is not in the export. */
  note: Note | null;
  /** Number of edges between the start note and this note. */
  depth: number;
  /** Edges from notes that are closer to the start note. */
  via: Relation[];
  /** Edges of this note that were not followed because of the per-note limit. */
  omitted: number;
}

export interface TraceLayer {
  /** Level of the notes in this layer; null collects notes missing from the export. */
  level: Level | null;
  steps: TraceStep[];
}

export interface TraceChain {
  root: Note | null;
  direction: "sources" | "dependents";
  /** Layers ordered from the highest level down to E0. The start note is not included. */
  layers: TraceLayer[];
  /** Number of notes in all layers. */
  size: number;
  /** True when the walk stopped at the total limit. */
  truncated: boolean;
  /** Neighbours of the start note that were not followed because of the per-note limit. */
  rootOmitted: number;
}

/** Notes of one level, counted per kind. */
export interface LevelCount {
  level: Level;
  total: number;
  kinds: { kind: string; count: number }[];
}

export interface NoteQuery {
  kind?: string;
  /** Equality filters. Key "subject" matches "type:ref"; every other key is a payload field (dots reach nested fields). */
  where?: Record<string, string | number | boolean | null>;
  /** Lower bound for valid_from, inclusive. */
  from?: string;
  /** Upper bound for valid_from, inclusive. A date without time includes the whole day. */
  to?: string;
  frame?: string;
}

// ---------------------------------------------------------------------------
// Org level: results/_orgs/<org>.json and the "orgs" list of index.json
// ---------------------------------------------------------------------------

/** An org as index.json lists it. */
export interface OrgRef {
  name: string;
  display_name: string;
  /** GitHub owner of the org. null when the configuration does not name one. */
  github: string | null;
  /** Names of the member repos, as written in index.json. */
  repos: string[];
}

export type OrgRepoSource = "file" | "inline" | "discovered";

/** ok: the repo was rolled up. failed: reading its export failed. missing: the repo has no board yet. */
export type OrgRepoStatus = "ok" | "failed" | "missing";

export interface OrgFinding {
  /** Id of the finding.ranked note in the export of the repo. */
  id: string;
  key: string;
  /** Rank inside its own repository. Ranks of two repos are not comparable. */
  rank: number;
  /** Score inside its own repository. */
  score: number;
  title: string;
  detector: string;
  category: string;
  modules: string[];
}

export interface OrgFindingCounts {
  ranked: number;
  not_analysed: number;
  by_detector: Record<string, number>;
  by_category: Record<string, number>;
  /** Detectors whose count hit the candidate cap: their counts are lower bounds. */
  at_cap: string[];
  /** The repo file overrides the ranking weights, which is one more reason scores differ between repos. */
  ranking_overridden: boolean;
}

export interface OrgTrendPoint {
  label: string;
  date: string;
  value: number;
  key: boolean;
}

export interface OrgTrendSeries {
  metric: string;
  points: OrgTrendPoint[];
}

export interface OrgDrift {
  pair: string;
  from_date: string;
  to_date: string;
  totals: Record<string, number>;
  directions: Record<string, number>;
}

export interface OrgRepo {
  name: string;
  display_name: string;
  github: string;
  source: OrgRepoSource;
  status: OrgRepoStatus;
  error: string | null;
  /** generated_at of the repo's own manifest when the rollup was written. */
  source_generated_at: string | null;
  head: Snapshot | null;
  findings: OrgFindingCounts;
  /** First ranked findings of the head snapshot, by rank. */
  top_findings: OrgFinding[];
  /** Repo-level metric values at head, by metric id. */
  metrics: Record<string, number>;
  trend: OrgTrendSeries[];
  drift: OrgDrift | null;
  usage: { input_tokens: number; output_tokens: number; cost_usd: number };
  links: { depends_on: number; used_by: number };
}

export type OrgEdgeKind = "java_import" | "npm_import" | "maven_dependency" | "npm_dependency";

export interface OrgEdgeSample {
  file: string;
  line: number;
  name: string;
}

/** src depends on dst. */
export interface OrgEdge {
  src: string;
  dst: string;
  kind: OrgEdgeKind | string;
  weight: number;
  files: number;
  exact: number;
  package: number;
  test_only: boolean;
  packages: string[];
  /** code.boundary note in the export of src. */
  consumer_note: string;
  /** code.boundary note in the export of dst. */
  provider_note: string;
  consumer_commit: string;
  provider_commit: string;
  samples: OrgEdgeSample[];
}

export interface OrgNode {
  repo: string;
  loc: number;
  findings: number;
}

export interface OrgExport {
  org: string;
  display_name: string;
  github: string | null;
  generated_at: string;
  content_hash: string;
  repos: OrgRepo[];
  totals: { repos: number; failed: number; ranked: number; loc: number; cost_usd: number; edges: number };
  graph: { nodes: OrgNode[]; edges: OrgEdge[]; ambiguous: number; unmatched_declared: number };
}
