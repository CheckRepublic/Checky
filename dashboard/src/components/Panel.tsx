import type { ReactNode } from "react";

import styles from "./Panel.module.css";

interface PanelProps {
  title: string;
  /** Short mono remark next to the title. */
  tag?: ReactNode;
  /** Controls at the right end of the header. */
  actions?: ReactNode;
  /** Columns of the twelve-column page grid. Default: full width. */
  span?: 4 | 5 | 6 | 7 | 8 | 12;
  /** No padding around the content, for tables that reach the panel edge. */
  flush?: boolean;
  id?: string;
  children: ReactNode;
}

/** The basic surface of every page: a titled box inside the page grid. */
export function Panel({ title, tag, actions, span = 12, flush = false, id, children }: PanelProps) {
  return (
    <section id={id} className={`${styles.panel} ${styles[`span${span}`]}`}>
      <header className={styles.header}>
        <h2 className={styles.title}>{title}</h2>
        {tag ? <span className={styles.tag}>{tag}</span> : null}
        {actions ? <div className={styles.actions}>{actions}</div> : null}
      </header>
      <div className={flush ? styles.flush : styles.body}>{children}</div>
    </section>
  );
}
