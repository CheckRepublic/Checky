import { num, rec, str } from "./payload";

// The files of a repository by role at every snapshot, read from the payload of its repo.snapshot notes
// (payload.by_role and payload.date, written by feed.git). Every number is a count of files, measured from
// the file tree. This file loads nothing, so a test can run it. Run: node --test scripts/file-mix.test.mjs

/** The roles in the order of the stack, bottom first. */
export const ROLES = ["production", "test", "generated", "other"] as const;
export type Role = (typeof ROLES)[number];

/** The words of the page for each role. */
export const ROLE_WORDS: Record<Role, string> = {
  production: "Production",
  test: "Test",
  generated: "Generated",
  other: "Other",
};

export interface MixPoint {
  /** The repo.snapshot note. */
  noteId: string;
  /** ISO time of the snapshot commit. */
  date: string;
  /** Files per role. null where the snapshot has no count for the role, for example "generated" at an old one. */
  counts: Record<Role, number | null>;
  /** Sum of the counts the snapshot has. */
  total: number;
}

interface NoteLike {
  id: string;
  payload: unknown;
}

/**
 * One point per repo.snapshot note that has a date and a count of production files, oldest first. A note
 * without by_role (an export from before feed.git wrote it) is left out, so an old export gives no points.
 */
export function fileMix(notes: readonly NoteLike[]): MixPoint[] {
  const points: MixPoint[] = [];
  for (const note of notes) {
    const payload = rec(note.payload);
    const date = str(payload.date);
    const roles = rec(payload.by_role);
    if (!date || Number.isNaN(Date.parse(date))) continue;
    const counts = Object.fromEntries(ROLES.map((role) => [role, num(roles[role])])) as Record<Role, number | null>;
    if (counts.production === null) continue;
    const total = ROLES.reduce((sum, role) => sum + (counts[role] ?? 0), 0);
    points.push({ noteId: note.id, date, counts, total });
  }
  return points.sort((a, b) => a.date.localeCompare(b.date) || a.noteId.localeCompare(b.noteId));
}

/** Test files per production file, or null without production files or without a test count. */
export function testRatio(point: MixPoint): number | null {
  const production = point.counts.production ?? 0;
  const test = point.counts.test;
  return production > 0 && test !== null ? test / production : null;
}

/** The roles any point has a count for, in stack order. */
export function rolesPresent(points: readonly MixPoint[]): Role[] {
  return ROLES.filter((role) => points.some((point) => point.counts[role] !== null));
}

export interface Band {
  role: Role;
  /** Per point: the low and the high edge of the band, in files. A missing count is a band of zero height. */
  edges: { low: number; high: number }[];
}

/** The stacked bands, production at the bottom. */
export function stack(points: readonly MixPoint[], roles: readonly Role[] = rolesPresent(points)): Band[] {
  const base = points.map(() => 0);
  return roles.map((role) => ({
    role,
    edges: points.map((point, index) => {
      const low = base[index] ?? 0;
      const high = low + (point.counts[role] ?? 0);
      base[index] = high;
      return { low, high };
    }),
  }));
}

/** "0.44", two decimals, fixed en-US. */
export function ratioText(value: number): string {
  return value.toFixed(2);
}

/**
 * The figure line: test files per production file at the first and at the newest snapshot. "" when either
 * end has no ratio, or with fewer than two points.
 */
export function ratioSentence(points: readonly MixPoint[], dateOf: (iso: string) => string = (iso) => iso.slice(0, 10)): string {
  const first = points[0];
  const last = points.at(-1);
  if (!first || !last || first === last) return "";
  const from = testRatio(first);
  const to = testRatio(last);
  if (from === null || to === null) return "";
  return `Test files per production file: ${ratioText(from)} on ${dateOf(first.date)}, ${ratioText(to)} on ${dateOf(last.date)}.`;
}

/** What Checky reads of the chart (docs/adr/0301): the newest mix, the total from first to newest, and the ratio. */
export function mixSummary(points: readonly MixPoint[], dateOf: (iso: string) => string = (iso) => iso.slice(0, 10)): string {
  const first = points[0];
  const last = points.at(-1);
  if (!first || !last) return "";
  const newest = rolesPresent([last])
    .map((role) => `${ROLE_WORDS[role].toLowerCase()} ${last.counts[role]}`)
    .join(", ");
  const from = testRatio(first);
  const to = testRatio(last);
  return [
    `files by role on ${dateOf(last.date)}: ${newest}`,
    first !== last ? `${first.total} files on ${dateOf(first.date)} to ${last.total} on ${dateOf(last.date)}` : "",
    from !== null && to !== null && first !== last ? `test files per production file ${ratioText(from)} to ${ratioText(to)}` : "",
  ]
    .filter(Boolean)
    .join("; ");
}
