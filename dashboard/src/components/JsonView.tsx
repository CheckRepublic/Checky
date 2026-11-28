import type { ReactNode } from "react";

import styles from "./JsonView.module.css";

interface JsonViewProps {
  value: unknown;
  /** Lines shown before the view is cut. */
  maxLines?: number;
}

const TOKEN = /("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g;

function colour(line: string, lineIndex: number): ReactNode[] {
  const parts: ReactNode[] = [];
  let last = 0;
  for (const match of line.matchAll(TOKEN)) {
    const start = match.index;
    if (start > last) parts.push(line.slice(last, start));
    const [text, quoted, colon, word] = match;
    const key = `${lineIndex}:${start}`;
    if (quoted && colon) {
      parts.push(
        <span key={key} className={styles.key}>
          {quoted}
        </span>,
        colon,
      );
    } else if (quoted) {
      parts.push(
        <span key={key} className={styles.string}>
          {quoted}
        </span>,
      );
    } else {
      parts.push(
        <span key={key} className={word ? styles.word : styles.number}>
          {text}
        </span>,
      );
    }
    last = start + text.length;
  }
  if (last < line.length) parts.push(line.slice(last));
  return parts;
}

/** Raw JSON, indented and coloured. Long values are cut after maxLines. */
export function JsonView({ value, maxLines = 400 }: JsonViewProps) {
  const lines = (JSON.stringify(value, null, 2) ?? "null").split("\n");
  const shown = lines.slice(0, maxLines);
  const hidden = lines.length - shown.length;

  return (
    <div className={styles.wrap}>
      <pre className={styles.json}>
        {shown.map((line, index) => (
          <span key={index} className={styles.line}>
            {colour(line, index)}
            {"\n"}
          </span>
        ))}
      </pre>
      {hidden > 0 ? <p className={styles.more}>{hidden.toLocaleString("en-US")} more lines are not shown here.</p> : null}
    </div>
  );
}
