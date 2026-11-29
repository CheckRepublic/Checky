import { NoteLink } from "@/components/NoteLink";
import { cn } from "@/lib/utils";
import { expandRows, firstValue, prepareRows, rowValue, runQuery, type Prepare, type ViewQuery } from "@/lib/viewQuery";

import { BlockCaption } from "./BlockCaption";
import { BlockEmpty, blockFrame } from "./blocks";
import { fieldLabel, formatChange, formatRowNumber, isNested, plainValue } from "./values";

interface CardsProps {
  repo: string;
  query: ViewQuery;
  /** Field with the name of a tile. */
  label: string;
  /** Field with the number or the word that stands large. */
  value?: string;
  /** Field with one sentence below. */
  text?: string;
  /** A list inside the payload: one tile per entry of it. */
  rows?: string;
  title?: string;
  /** Field with the number the value is set against, a baseline or a before: the tile shows the change. */
  compare?: string;
  prepare?: Prepare;
}

const MAX_CARDS = 8;
/** Longer than this, a label is a sentence and not a name. */
const LONG_LABEL = 48;

/** A row of tiles, one per note or per entry of a list: a name, a large value and a sentence (docs/adr/0345). */
export async function Cards({ repo, query, label, value, text, rows: list, title, compare, prepare }: CardsProps) {
  const result = await runQuery(repo, query);
  const all = prepareRows(expandRows(result.notes, list), prepare);
  const rows = all.slice(0, MAX_CARDS);
  const read = (row: (typeof rows)[number], field: string | undefined): string => {
    if (!field) return "";
    const found = firstValue(rowValue(row, field));
    if (found === null || found === undefined || isNested(found)) return "";
    if (typeof found === "number") return formatRowNumber(row, field, found);
    // the key of an object is a field name ("bot_comments"): it reads as words
    return field === "key" && typeof found === "string" ? fieldLabel(found) : plainValue(found);
  };
  const sources = [...new Map(rows.map((row) => [row.note.id, row.note])).values()];
  return (
    <figure className={blockFrame}>
      <BlockCaption name="Cards" query={query} result={result} title={title} entries={list ? { count: all.length, of: fieldLabel(list) } : undefined} />
      {rows.length === 0 ? (
        <BlockEmpty>No note matches this query.</BlockEmpty>
      ) : (
        <ul className={cn("m-0 grid list-none gap-3 p-0", text || rows.some((row) => read(row, label).length > LONG_LABEL) ? "grid-cols-[repeat(auto-fill,minmax(min(100%,280px),1fr))]" : "grid-cols-[repeat(auto-fill,minmax(min(100%,160px),1fr))]")}>
          {rows.map((row) => {
            // a name is words: a field that holds a number is no name, so the tile leads with its value
            const name = typeof firstValue(rowValue(row, label)) === "number" ? "" : read(row, label);
            const large = read(row, value);
            const sentence = read(row, text);
            // the change against the number it is set to: its direction as an arrow, its size as a percentage
            const now = value ? firstValue(rowValue(row, value)) : null;
            const before = compare ? firstValue(rowValue(row, compare)) : null;
            const change = typeof now === "number" && typeof before === "number" && before !== 0 ? (now - before) / Math.abs(before) : null;
            return (
              <li key={row.key} className="flex min-w-0 flex-col gap-1.5 rounded-lg border border-border bg-card px-4 py-3.5">
                {/* a name is a few words. A whole sentence as the name reads below the value, as the sentence of the tile */}
                {name && name.length <= LONG_LABEL ? <span className="text-xs font-medium text-muted-foreground [overflow-wrap:anywhere]">{name}</span> : null}
                {large ? (
                  <span className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                    <span className="text-2xl leading-tight font-semibold text-foreground tabular-nums [overflow-wrap:anywhere]">{large}</span>
                    {change !== null ? (
                      <span className="rounded-full bg-muted px-1.5 py-0.5 text-xs font-medium whitespace-nowrap text-foreground tabular-nums">
                        <span aria-hidden="true" className="mr-0.5">{change > 0 ? "↑" : change < 0 ? "↓" : "→"}</span>
                        {formatChange(change)}
                      </span>
                    ) : null}
                  </span>
                ) : null}
                {compare && typeof before === "number" ? <span className="text-xs text-faint tabular-nums">from {read(row, compare)}</span> : null}
                {name.length > LONG_LABEL ? <span className="text-[13px] leading-relaxed text-muted-foreground [overflow-wrap:anywhere]">{name}</span> : null}
                {sentence ? <span className="text-[13px] leading-relaxed text-muted-foreground [overflow-wrap:anywhere]">{sentence}</span> : null}
                {!list ? <NoteLink repo={repo} id={row.note.id} className="mt-auto pt-1 text-[11px] text-faint no-underline hover:text-primary" /> : null}
              </li>
            );
          })}
        </ul>
      )}
      {all.length > rows.length ? <p className="text-xs text-muted-foreground">The first {rows.length} of {all.length.toLocaleString("en-US")}.</p> : null}
      {list && sources.length > 0 && sources.length <= 3 ? (
        <p className="flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-faint">
          <span>From</span>
          {sources.map((note) => (
            <NoteLink key={note.id} repo={repo} id={note.id} className="text-xs" title={note.summary}>
              {note.summary.length > 90 ? `${note.summary.slice(0, 87)}...` : note.summary || note.id}
            </NoteLink>
          ))}
        </p>
      ) : null}
    </figure>
  );
}
