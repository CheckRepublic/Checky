// Releases as quiet marks on a time axis: read from the deploy.event notes of feed.ci, only those of type "release".
// Pure, so scripts/releaseMarks.test.mjs runs it without the app. No person data: a release has a name, a date and a commit.

/** One published release. */
export interface Release {
  name: string;
  /** ISO date and time it was published. */
  date: string;
  time: number;
}

/** A release placed on a chart, x in the units of its viewBox. */
export interface ReleaseMark extends Release {
  x: number;
}

interface NoteLike {
  payload: Record<string, unknown>;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "24 Nov 2026", in UTC, so the server and the browser write the same text. */
export function releaseDay(time: number): string {
  const date = new Date(time);
  return `${date.getUTCDate()} ${MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
}

/** "Nov 2026". */
function releaseMonth(time: number): string {
  const date = new Date(time);
  return `${MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
}

/** The releases among deploy.event notes, oldest first. Deployments of other types, and notes without a name or a date, are left out. */
export function releasesOf(notes: readonly NoteLike[]): Release[] {
  const releases: Release[] = [];
  for (const note of notes) {
    const { type, name, created_at: created } = note.payload;
    if (type !== "release" || typeof name !== "string" || name.trim() === "" || typeof created !== "string") continue;
    const time = Date.parse(created);
    if (Number.isNaN(time)) continue;
    releases.push({ name: name.trim(), date: created, time });
  }
  return releases.sort((a, b) => a.time - b.time || a.name.localeCompare(b.name));
}

/** The releases from min to max, both included. */
export function releasesWithin(releases: readonly Release[], min: number, max: number): Release[] {
  if (!Number.isFinite(min) || !Number.isFinite(max) || max < min) return [];
  return releases.filter((release) => release.time >= min && release.time <= max);
}

/** Releases on a true time axis: those from min to max, both included, at x = scale(time). */
export function marksOnTime(releases: readonly Release[], min: number, max: number, scale: (time: number) => number): ReleaseMark[] {
  return releasesWithin(releases, min, max).map((release) => ({ ...release, x: scale(release.time) }));
}

/**
 * Releases on an axis whose snapshots sit at even distances (the ribbon of the drift page). A release between two
 * neighbouring snapshots is placed between their x by its share of the time between them. Releases before the
 * first or after the last snapshot are left out. Two snapshots at the same time share one x, so a release there sits on it.
 */
export function marksBetweenSnapshots(releases: readonly Release[], times: readonly number[], xs: readonly number[]): ReleaseMark[] {
  const n = Math.min(times.length, xs.length);
  if (n < 2) return [];
  const first = times[0] ?? NaN;
  const last = times[n - 1] ?? NaN;
  const marks: ReleaseMark[] = [];
  for (const release of releases) {
    if (!(release.time >= first && release.time <= last)) continue;
    let index = 0;
    // The last step whose start is at or before the release.
    while (index < n - 2 && (times[index + 1] ?? Infinity) <= release.time) index++;
    const from = times[index] ?? first;
    const to = times[index + 1] ?? last;
    const left = xs[index] ?? 0;
    const right = xs[index + 1] ?? left;
    const share = to - from > 0 ? Math.min(1, Math.max(0, (release.time - from) / (to - from))) : 0;
    marks.push({ ...release, x: left + share * (right - left) });
  }
  return marks;
}

/** The newest of the marks by date, or undefined when there are none. */
function newest(marks: readonly Release[]): Release | undefined {
  return marks.reduce<Release | undefined>((best, mark) => (best === undefined || mark.time >= best.time ? mark : best), undefined);
}

/** "112 releases since Oct 2024, the newest 10.8 on 24 Nov 2026". Empty without marks. */
export function releaseCaption(marks: readonly Release[]): string {
  const latest = newest(marks);
  const oldest = marks.reduce<Release | undefined>((best, mark) => (best === undefined || mark.time < best.time ? mark : best), undefined);
  if (!latest || !oldest) return "";
  if (marks.length === 1) return `1 release, ${latest.name} on ${releaseDay(latest.time)}`;
  return `${marks.length} releases since ${releaseMonth(oldest.time)}, the newest ${latest.name} on ${releaseDay(latest.time)}`;
}

/** The sentence for a screen reader, with its full stop. Empty without marks. */
export function releaseSentence(marks: readonly Release[]): string {
  const caption = releaseCaption(marks);
  return caption ? `Ticks on the axis: ${caption}.` : "";
}

/** The clause for Checky's chart summary (docs/adr/0301): no full stop inside. Empty without marks. */
export function releaseClause(marks: readonly Release[]): string {
  const latest = newest(marks);
  if (!latest) return "";
  return `${marks.length} ${marks.length === 1 ? "release" : "releases"} marked, newest ${latest.name} on ${releaseDay(latest.time)}`;
}

/** The hover title of one tick. */
export function releaseTitle(release: Release): string {
  return `Release ${release.name}, ${releaseDay(release.time)}`;
}
