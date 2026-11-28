import { NoteLink } from "@/components/NoteLink";
import type { Note, ThinkerType } from "@/lib/types";
import { joinClauses, topList } from "@/lib/chartSummary";
import { cn } from "@/lib/utils";
import { fieldValue, firstValue, runQuery, type ViewQuery } from "@/lib/viewQuery";

import { BlockCaption } from "./BlockCaption";
import { BlockEmpty, blockFrame } from "./blocks";
import { fieldLabel, isIsoDate } from "./values";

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
/** Who wrote a note, as the fill of its dot on the strip. */
const DOT: Record<ThinkerType, string> = {
  deterministic: "fill-det",
  llm: "fill-llm-strong",
  decision_model: "fill-card stroke-dm-border stroke-[1.5] [stroke-dasharray:2_2]",
  feeder: "fill-muted-foreground",
};

// The rail runs through all rows (before), the pin sits on it (after).
const PIN =
  "relative self-stretch before:absolute before:-top-1.5 before:-bottom-1.5 before:left-1.5 before:w-px before:bg-border after:absolute after:top-1.5 after:left-0.5 after:size-2.5 after:rounded-full after:ring-2 after:ring-card";
const PIN_COLOR: Record<ThinkerType, string> = {
  deterministic: "after:bg-det",
  llm: "after:bg-llm-strong",
  decision_model: "after:border after:border-dashed after:border-dm-border after:bg-card",
  feeder: "after:bg-muted-foreground",
};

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
      <figure className={blockFrame}>
        {caption}
        <BlockEmpty>{result.total === 0 ? "No note matches this query." : `None of the notes has a date in the field "${at}".`}</BlockEmpty>
      </figure>
    );
  }

  const min = entries[0]?.time ?? 0;
  const max = entries.at(-1)?.time ?? 1;
  const span = max - min;
  const x = (time: number) => (span === 0 ? STRIP.width / 2 : STRIP.left + ((time - min) / span) * (STRIP.width - STRIP.left - STRIP.right));
  const ticks = span === 0 ? [] : axisTicks(min, max);
  const shown = entries.slice(0, MAX_ROWS);
  // What Checky reads of the strip: how many notes over which time, the busiest months and the newest note.
  const months = new Map<string, number>();
  for (const entry of entries) months.set(entry.date.slice(0, 7), (months.get(entry.date.slice(0, 7)) ?? 0) + 1);
  const data = joinClauses([
    `${entries.length} ${entries.length === 1 ? "note" : "notes"} from ${entries[0]?.date} to ${entries.at(-1)?.date}`,
    months.size > 1 ? `most in a month: ${topList([...months].map(([month, count]) => ({ name: month, value: count })), 2)}` : "",
    `newest: ${entries.at(-1)?.note.summary ?? ""}`,
  ]);

  return (
    <figure className={blockFrame} data-checky-data={data}>
      {caption}
      <svg className="block h-auto w-full max-w-[760px]" viewBox={`0 0 ${STRIP.width} ${STRIP.height}`} role="img" aria-label={`${entries.length} notes from ${entries[0]?.date} to ${entries.at(-1)?.date}`}>
        <line className="stroke-border-strong" x1={4} x2={STRIP.width - 4} y1={STRIP.axis} y2={STRIP.axis} />
        {ticks.map((tick) => (
          <g key={tick.time}>
            <line className="stroke-border-strong" x1={x(tick.time)} x2={x(tick.time)} y1={STRIP.axis - 4} y2={STRIP.axis + 4} />
            <text className="fill-faint font-mono text-[10.5px] tabular-nums" x={x(tick.time)} y={STRIP.height - 4} textAnchor="middle">
              {tick.label}
            </text>
          </g>
        ))}
        {entries.map((entry) => (
          <circle key={entry.note.id} className={cn("stroke-card stroke-2", DOT[thinkerTypes[entry.note.thinker] ?? "feeder"])} cx={x(entry.time)} cy={STRIP.axis} r={4.5}>
            <title>{`${entry.date}: ${entry.note.summary}`}</title>
          </circle>
        ))}
      </svg>
      <ol className="m-0 flex list-none flex-col p-0">
        {shown.map((entry) => (
          <li key={entry.note.id} className="grid grid-cols-[86px_14px_minmax(0,1fr)] items-baseline gap-x-2.5 py-1.5">
            <time className="text-right font-mono text-xs text-muted-foreground tabular-nums" dateTime={entry.date}>
              {entry.date}
            </time>
            <i className={cn(PIN, PIN_COLOR[thinkerTypes[entry.note.thinker] ?? "feeder"])} aria-hidden="true" />
            <span className="flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-0.5 text-[13.5px]">
              <NoteLink repo={repo} id={entry.note.id}>
                {entry.note.summary || entry.note.id}
              </NoteLink>
              <span className="font-mono text-[11px] text-faint">{entry.note.kind}</span>
            </span>
          </li>
        ))}
      </ol>
      {entries.length > shown.length ? <p className="text-xs text-muted-foreground">First {shown.length} of {entries.length} notes.</p> : null}
      {fallback > 0 ? (
        <p className="text-xs text-muted-foreground">
          {fallback} {fallback === 1 ? "note has" : "notes have"} no date in &quot;{at}&quot; and {fallback === 1 ? "is" : "are"} placed by valid_from.
        </p>
      ) : null}
      {undated > 0 ? <p className="text-xs text-muted-foreground">{undated} notes without any date are left out.</p> : null}
    </figure>
  );
}
