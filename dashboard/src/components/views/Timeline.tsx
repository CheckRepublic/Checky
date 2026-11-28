import { KindChip } from "@/components/KindChip";
import { NoteLink } from "@/components/NoteLink";
import type { Note, ThinkerType } from "@/lib/types";
import { fieldValue, firstValue, runQuery, type ViewQuery } from "@/lib/viewQuery";

import { BlockCaption } from "./BlockCaption";
import styles from "./Timeline.module.css";
import { fieldLabel, isIsoDate } from "./values";
import shared from "./views.module.css";

interface TimelineProps {
  repo: string;
  query: ViewQuery;
  /** Field with the date of a note. Notes without a date in it fall back to valid_from. */
  at: string;
  thinkerTypes?: Record<string, ThinkerType>;
}

interface Entry {
  note: Note;
  time: number;
  date: string;
}

const MAX_ROWS = 120;
/** Notes placed on the strip. More dots than this cannot be told apart on its width. */
const MAX_DOTS = 600;
const STRIP = { width: 720, height: 46, left: 30, right: 30, axis: 22 };

function axisTicks(min: number, max: number): { time: number; label: string }[] {
  const first = new Date(min);
  const last = new Date(max);
  const months = (last.getUTCFullYear() - first.getUTCFullYear()) * 12 + last.getUTCMonth() - first.getUTCMonth();
  const step = months <= 8 ? 1 : months <= 30 ? 3 : months <= 72 ? 12 : 24;
  const ticks: { time: number; label: string }[] = [];
  const cursor = new Date(Date.UTC(first.getUTCFullYear(), step >= 12 ? 0 : Math.floor(first.getUTCMonth() / step) * step, 1));
  for (let guard = 0; guard < 80 && cursor.getTime() <= max; guard++) {
    if (cursor.getTime() >= min) {
      const iso = cursor.toISOString();
      ticks.push({ time: cursor.getTime(), label: step >= 12 ? iso.slice(0, 4) : iso.slice(0, 7) });
    }
    cursor.setUTCMonth(cursor.getUTCMonth() + step);
  }
  return ticks;
}

/** Notes in the order of a date field: a strip that shows where they fall in time, then the list. */
export async function Timeline({ repo, query, at, thinkerTypes = {} }: TimelineProps) {
  const result = await runQuery(repo, query);
  const entries: Entry[] = [];
  let fallback = 0;
  let undated = 0;
  for (const note of result.notes.slice(0, MAX_DOTS)) {
    let value = firstValue(fieldValue(note, at));
    if (!isIsoDate(value)) {
      value = note.valid_from;
      if (isIsoDate(value)) fallback++;
    }
    if (!isIsoDate(value)) {
      undated++;
      continue;
    }
    entries.push({ note, time: Date.parse(value), date: new Date(Date.parse(value)).toISOString().slice(0, 10) });
  }
  entries.sort((a, b) => a.time - b.time || a.note.id.localeCompare(b.note.id));

  const caption = <BlockCaption name="Time line" query={query} result={result} detail={`by ${fieldLabel(at).toLowerCase()}`} shown={MAX_DOTS} />;
  if (entries.length === 0) {
    return (
      <figure className={shared.block}>
        {caption}
        <p className={shared.emptyBlock}>{result.total === 0 ? "No note matches this query." : `None of the notes has a date in the field "${at}".`}</p>
      </figure>
    );
  }

  const min = entries[0]?.time ?? 0;
  const max = entries.at(-1)?.time ?? 1;
  const span = max - min;
  const x = (time: number) => (span === 0 ? STRIP.width / 2 : STRIP.left + ((time - min) / span) * (STRIP.width - STRIP.left - STRIP.right));
  const ticks = span === 0 ? [] : axisTicks(min, max);
  const shown = entries.slice(0, MAX_ROWS);

  return (
    <figure className={shared.block}>
      {caption}
      <svg className={styles.strip} viewBox={`0 0 ${STRIP.width} ${STRIP.height}`} role="img" aria-label={`${entries.length} notes from ${entries[0]?.date} to ${entries.at(-1)?.date}`}>
        <line className={styles.axis} x1={4} x2={STRIP.width - 4} y1={STRIP.axis} y2={STRIP.axis} />
        {ticks.map((tick) => (
          <g key={tick.time}>
            <line className={styles.tickLine} x1={x(tick.time)} x2={x(tick.time)} y1={STRIP.axis - 4} y2={STRIP.axis + 4} />
            <text className={styles.tickText} x={x(tick.time)} y={STRIP.height - 4} textAnchor="middle">
              {tick.label}
            </text>
          </g>
        ))}
        {entries.map((entry) => (
          <circle key={entry.note.id} className={`${styles.dot} ${styles[thinkerTypes[entry.note.thinker] ?? "plain"] ?? ""}`} cx={x(entry.time)} cy={STRIP.axis} r={4.5}>
            <title>{`${entry.date}: ${entry.note.summary}`}</title>
          </circle>
        ))}
      </svg>
      <ol className={styles.list}>
        {shown.map((entry) => (
          <li key={entry.note.id} className={styles.row}>
            <time className={styles.date} dateTime={entry.date}>
              {entry.date}
            </time>
            <i className={`${styles.pin} ${styles[thinkerTypes[entry.note.thinker] ?? "plain"] ?? ""}`} aria-hidden="true" />
            <span className={styles.what}>
              <KindChip kind={entry.note.kind} />
              <NoteLink repo={repo} id={entry.note.id}>
                {entry.note.summary || entry.note.id}
              </NoteLink>
            </span>
          </li>
        ))}
      </ol>
      {entries.length > shown.length ? <p className={styles.remark}>First {shown.length} of {entries.length} notes.</p> : null}
      {fallback > 0 ? (
        <p className={styles.remark}>
          {fallback} {fallback === 1 ? "note has" : "notes have"} no date in &quot;{at}&quot; and {fallback === 1 ? "is" : "are"} placed by valid_from.
        </p>
      ) : null}
      {undated > 0 ? <p className={styles.remark}>{undated} notes without any date are left out.</p> : null}
    </figure>
  );
}
