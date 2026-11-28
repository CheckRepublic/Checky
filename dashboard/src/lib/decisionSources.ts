import type { Note } from "./types";

// Readers of payload fields, kept here so the file runs under plain Node in its test.
const str = (value: unknown, fallback = ""): string => (typeof value === "string" ? value : fallback);
const num = (value: unknown): number | null => (typeof value === "number" && Number.isFinite(value) ? value : null);
const strList = (value: unknown): string[] => (Array.isArray(value) ? value.filter((entry): entry is string => typeof entry === "string") : []);

// What a derived decision was written from, sorted for a reader: one row per pull request, issue and
// commit, and the measurements apart. A pull request reaches a decision twice, as the change and as the
// pull request note, so the two are merged into one row.

export interface SourceRow {
  /** The note the row opens. For a pull request the change, when the decision cites it. */
  note: Note;
  /** "PR #12814", "Issue #7773", or the short id of a lone commit. */
  label: string;
  title: string;
  /** The page on GitHub, when the repository is known. */
  url: string | null;
  /** The decision names this source for its reason. */
  statesReason: boolean;
}

export interface SourceGroups {
  pulls: SourceRow[];
  issues: SourceRow[];
  commits: SourceRow[];
  /** The time windows the decision was derived from. */
  changepoints: Note[];
  /** Measured differences between two snapshots. */
  measurements: Note[];
  /** Everything else, for example the review that confirmed the decision. */
  other: Note[];
}

/** Titles of pull requests often start with a label in back-ticks ("`Development`: ..."). It says nothing here. */
function plain(title: string): string {
  return title.replace(/^`[^`]+`:\s*/, "").trim();
}

export function groupSources(sources: readonly Note[], reasonSourceIds: readonly string[] = [], github?: string): SourceGroups {
  const reasons = new Set(reasonSourceIds);
  const pulls = new Map<number, SourceRow>();
  const groups: SourceGroups = { pulls: [], issues: [], commits: [], changepoints: [], measurements: [], other: [] };
  const base = github ? `https://github.com/${github}` : null;

  for (const note of sources) {
    const statesReason = reasons.has(note.id);
    if (note.kind === "change" || note.kind === "github.pull_request") {
      const number = num(note.kind === "change" ? note.payload.pr_number : note.payload.number);
      if (number === null) {
        // a change without a pull request is a lone commit
        const sha = strList(note.payload.commits)[0] ?? "";
        groups.commits.push({
          note,
          label: sha ? sha.slice(0, 10) : str(note.payload.change_id, "commit"),
          title: plain(str(note.payload.title, note.summary)),
          url: base && sha ? `${base}/commit/${sha}` : null,
          statesReason,
        });
        continue;
      }
      const known = pulls.get(number);
      pulls.set(number, {
        // the change carries the files and modules, so it is the better note to open
        note: known && known.note.kind === "change" ? known.note : note,
        label: `PR #${number}`,
        title: known?.title || plain(str(note.payload.title, note.summary)),
        url: base ? `${base}/pull/${number}` : str(note.payload.url) || known?.url || null,
        statesReason: statesReason || (known?.statesReason ?? false),
      });
    } else if (note.kind === "github.issue") {
      const number = num(note.payload.number);
      groups.issues.push({
        note,
        label: number !== null ? `Issue #${number}` : "Issue",
        title: plain(str(note.payload.title, note.summary)),
        url: base && number !== null ? `${base}/issues/${number}` : str(note.payload.url) || null,
        statesReason,
      });
    } else if (note.kind === "drift.changepoint") {
      groups.changepoints.push(note);
    } else if (note.kind === "drift.item") {
      groups.measurements.push(note);
    } else {
      groups.other.push(note);
    }
  }
  groups.pulls = [...pulls.entries()].sort(([a], [b]) => a - b).map(([, row]) => row);
  groups.issues.sort((a, b) => a.label.localeCompare(b.label, undefined, { numeric: true }));
  return groups;
}

/** "3 pull requests, 1 issue, 4 measurements": what a folded card says about its sources. */
export function sourceSummary(groups: SourceGroups): string {
  const count = (n: number, one: string, many: string) => (n > 0 ? `${n} ${n === 1 ? one : many}` : null);
  return [
    count(groups.pulls.length, "pull request", "pull requests"),
    count(groups.issues.length, "issue", "issues"),
    count(groups.commits.length, "commit", "commits"),
    count(groups.changepoints.length + groups.measurements.length, "measurement", "measurements"),
  ]
    .filter((part) => part !== null)
    .join(", ");
}
