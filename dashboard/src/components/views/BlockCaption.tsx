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
}

const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/**
 * Title of a generic block, then one quiet line with where its data comes from and how much of it is shown.
 * Must stay the first child of the block's <figure>, since it renders a <figcaption>.
 */
export function BlockCaption({ name, query, result, detail, shown }: BlockCaptionProps) {
  const drawn = Math.min(shown ?? result.notes.length, result.notes.length);
  const cut = result.total > drawn;
  const count = cut
    ? `first ${drawn.toLocaleString("en-US")} of ${result.total.toLocaleString("en-US")} notes`
    : `${result.total.toLocaleString("en-US")} ${result.total === 1 ? "note" : "notes"}`;
  return (
    <figcaption className="flex min-w-0 flex-col gap-0.5">
      <span className="text-sm leading-snug font-semibold text-foreground">{detail ? sentence(detail) : name}</span>
      <span className="text-xs text-faint">
        {detail ? `${name} · ` : ""}
        {count} ·{" "}
        <span className="font-mono [overflow-wrap:anywhere]" title="The board query behind this block">
          {describeQuery(query)}
        </span>
      </span>
    </figcaption>
  );
}
