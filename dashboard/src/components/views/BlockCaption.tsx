import { describeQuery, type QueryResult, type ViewQuery } from "@/lib/viewQuery";

interface BlockCaptionProps {
  /** Name of the component, for example "Table". */
  name: string;
  query: ViewQuery;
  result: QueryResult;
  /** What the block shows of the notes, for example "score by title". */
  detail?: string;
  /** Notes the block draws, when it draws fewer than the query returned. */
  shown?: number;
  /** The heading the answer gave the block. It replaces the name of the component. */
  title?: string;
  /** With rows from a list: how many entries, and the name of the list. */
  entries?: { count: number; of: string };
  /** The view filtered, sorted, grouped or cut the rows: the count is what is left of them. */
  prepared?: boolean;
}

const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/**
 * Title of a generic block, then one quiet line with where its data comes from and how much of it is shown.
 * Must stay the first child of the block's <figure>, since it renders a <figcaption>.
 */
export function BlockCaption({ name, query, result, detail, shown, title, entries, prepared }: BlockCaptionProps) {
  const drawn = Math.min(shown ?? result.notes.length, result.notes.length);
  const cut = result.total > drawn;
  const count = cut
    ? `first ${drawn.toLocaleString("en-US")} of ${result.total.toLocaleString("en-US")} notes`
    : `${result.total.toLocaleString("en-US")} ${result.total === 1 ? "note" : "notes"}`;
  return (
    <figcaption className="flex min-w-0 flex-col gap-0.5">
      <span className="text-sm leading-snug font-semibold text-foreground">{title || (detail ? sentence(detail) : entries ? sentence(entries.of) : name)}</span>
      <span className="text-xs text-faint">
        {title && detail ? `${sentence(detail)} · ` : !title && detail ? `${name} · ` : ""}
        {entries ? `${entries.count.toLocaleString("en-US")} ${entries.count === 1 ? "entry" : "entries"}${prepared ? ", selected by Checky," : ""} from ` : prepared ? "selected by Checky from " : ""}
        {count} ·{" "}
        <span className="font-mono [overflow-wrap:anywhere]" title="The board query behind this block">
          {describeQuery(query)}
        </span>
      </span>
    </figcaption>
  );
}
