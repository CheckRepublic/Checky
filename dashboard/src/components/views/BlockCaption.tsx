import { describeQuery, type QueryResult, type ViewQuery } from "@/lib/viewQuery";

import styles from "./views.module.css";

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

/** One mono line above a generic block: where its data comes from and how much of it is shown. */
export function BlockCaption({ name, query, result, detail, shown }: BlockCaptionProps) {
  const drawn = Math.min(shown ?? result.notes.length, result.notes.length);
  const cut = result.total > drawn;
  return (
    <p className={styles.caption}>
      <b>{name}</b>
      {detail ? <span>{detail}</span> : null}
      <span title="The board query behind this block">{describeQuery(query)}</span>
      <span>
        {cut ? `first ${drawn.toLocaleString("en-US")} of ${result.total.toLocaleString("en-US")} notes` : `${result.total.toLocaleString("en-US")} ${result.total === 1 ? "note" : "notes"}`}
      </span>
    </p>
  );
}
