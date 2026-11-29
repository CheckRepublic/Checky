import { NoteLink } from "@/components/NoteLink";
import { expandRows, firstValue, prepareRows, rowValue, runQuery, type Prepare, type ViewQuery } from "@/lib/viewQuery";

import { BlockCaption } from "./BlockCaption";
import { BlockEmpty, blockFrame } from "./blocks";
import { fieldLabel, formatChange, formatRowNumber, plainValue } from "./values";

interface CompareProps {
  repo: string;
  query: ViewQuery;
  /** Field with the name of a line. */
  label: string;
  /** Field with the earlier number, or the baseline. */
  from: string;
  /** Field with the later number. */
  to: string;
  rows?: string;
  prepare?: Prepare;
  title?: string;
}

const MAX_LINES = 20;

/**
 * Before and after, one line per note or per entry (docs/adr/0352): the two numbers as points on a track of
 * their own, the way between them drawn, and the change as a percentage. Every line has its own scale from
 * zero, since the lines of one block often hold different measures (a share, a count, a time).
 */
export async function Compare({ repo, query, label, from, to, rows: list, prepare, title }: CompareProps) {
  const result = await runQuery(repo, query);
  const all = prepareRows(expandRows(result.notes, list), prepare);
  const lines = all
    .map((row) => ({ row, name: plainValue(firstValue(rowValue(row, label))), a: firstValue(rowValue(row, from)), b: firstValue(rowValue(row, to)) }))
    .filter((line): line is typeof line & { a: number; b: number } => typeof line.a === "number" && typeof line.b === "number")
    .slice(0, MAX_LINES);
  const sources = [...new Map(lines.map((line) => [line.row.note.id, line.row.note])).values()];
  const prepared = Boolean(prepare && ((prepare.filter && Object.keys(prepare.filter).length > 0) || prepare.group || prepare.limit));
  return (
    <figure className={blockFrame}>
      <BlockCaption name="Compare" query={query} result={result} title={title} detail={`${fieldLabel(from)} against ${fieldLabel(to).toLowerCase()}`}
        entries={list ? { count: all.length, of: fieldLabel(list) } : undefined} prepared={prepared} />
      {lines.length === 0 ? (
        <BlockEmpty>{all.length === 0 ? "No note matches this query." : `No line has a number in both "${from}" and "${to}".`}</BlockEmpty>
      ) : (
        <ul className="m-0 grid list-none grid-cols-[minmax(110px,1.1fr)_minmax(120px,1.4fr)_max-content_max-content] items-center gap-x-4 gap-y-2.5 p-0 text-[13px]">
          <li className="contents text-xs text-faint" aria-hidden="true">
            <span />
            <span className="flex items-center gap-3">
              <span className="flex items-center gap-1"><i className="block size-2 rounded-full border-[1.5px] border-muted-foreground" />{fieldLabel(from)}</span>
              <span className="flex items-center gap-1"><i className="block size-2 rounded-full bg-chart-1" />{fieldLabel(to)}</span>
            </span>
            <span />
            <span />
          </li>
          {lines.map(({ row, name, a, b }) => {
            const top = Math.max(Math.abs(a), Math.abs(b)) * 1.08 || 1;
            const at = (value: number) => Math.max(0, Math.min(100, (Math.abs(value) / top) * 100));
            const change = a !== 0 ? (b - a) / Math.abs(a) : null;
            return (
              <li key={row.key} className="contents">
                <span className="min-w-0 text-foreground [overflow-wrap:anywhere]">{name || "none"}</span>
                <span className="relative block h-4" title={`${formatRowNumber(row, from, a)} to ${formatRowNumber(row, to, b)}`}>
                  <i className="absolute inset-x-0 top-1/2 block h-px -translate-y-1/2 bg-border" />
                  <i className="absolute top-1/2 block h-[3px] -translate-y-1/2 rounded-full bg-chart-1/50" style={{ left: `${Math.min(at(a), at(b))}%`, width: `${Math.abs(at(b) - at(a))}%` }} />
                  <i className="absolute top-1/2 block size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-[1.5px] border-muted-foreground bg-card" style={{ left: `${at(a)}%` }} />
                  <i className="absolute top-1/2 block size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-chart-1" style={{ left: `${at(b)}%` }} />
                </span>
                <span className="text-right whitespace-nowrap text-muted-foreground tabular-nums">
                  {formatRowNumber(row, from, a)} <span aria-hidden="true" className="text-faint">→</span> <span className="font-semibold text-foreground">{formatRowNumber(row, to, b)}</span>
                </span>
                <span className="text-right text-xs font-medium whitespace-nowrap text-foreground tabular-nums">
                  {change === null ? "" : (
                    <>
                      <span aria-hidden="true" className="mr-0.5 text-faint">{change > 0 ? "↑" : change < 0 ? "↓" : "→"}</span>
                      {formatChange(change)}
                    </>
                  )}
                </span>
              </li>
            );
          })}
        </ul>
      )}
      {all.length > lines.length && lines.length === MAX_LINES ? <p className="text-xs text-muted-foreground">The first {MAX_LINES} of {all.length.toLocaleString("en-US")}.</p> : null}
      {sources.length > 0 && sources.length <= 3 ? (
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
