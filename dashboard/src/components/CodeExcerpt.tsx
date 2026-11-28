import { lineRange, shortCommit } from "@/lib/format";

import styles from "./CodeExcerpt.module.css";

interface CodeExcerptProps {
  path: string;
  /** Number of the first line of text. */
  start: number;
  end?: number | null;
  text: string;
  language?: string | null;
  commit?: string | null;
  /** Link to the same lines on GitHub. */
  url?: string | null;
  /** Lines shown before the excerpt is cut. */
  maxLines?: number;
}

/** Code with line numbers, the file path and a link to GitHub. */
export function CodeExcerpt({ path, start, end, text, language, commit, url, maxLines }: CodeExcerptProps) {
  const lines = text.replace(/\n$/, "").split("\n");
  const shown = maxLines ? lines.slice(0, maxLines) : lines;
  const hidden = lines.length - shown.length;
  const last = end ?? start + lines.length - 1;
  const width = String(start + shown.length - 1).length;

  return (
    <figure className={styles.excerpt}>
      <figcaption className={styles.caption}>
        <span className={styles.path} title={path}>
          {path}
        </span>
        <span className={styles.meta}>{lineRange(start, last)}</span>
        {language ? <span className={styles.meta}>{language}</span> : null}
        {commit ? <span className={styles.meta}>@{shortCommit(commit)}</span> : null}
        {url ? (
          <a className={styles.link} href={url} target="_blank" rel="noreferrer">
            Open on GitHub
          </a>
        ) : null}
      </figcaption>
      <pre className={styles.code}>
        <code>
          {shown.map((line, index) => (
            <span key={index} className={styles.line}>
              <span className={styles.number} style={{ width: `${width + 1}ch` }} aria-hidden="true">
                {start + index}
              </span>
              <span className={styles.text}>{line.length > 0 ? line : " "}</span>
              {"\n"}
            </span>
          ))}
        </code>
      </pre>
      {hidden > 0 ? (
        <p className={styles.more}>
          {hidden} more {hidden === 1 ? "line" : "lines"} in this excerpt.
        </p>
      ) : null}
    </figure>
  );
}
