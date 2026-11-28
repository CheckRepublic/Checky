import type { ReactNode } from "react";

import styles from "./PageHeader.module.css";

interface PageHeaderProps {
  /** Name of the view, for example "Runs and cost". */
  eyebrow?: ReactNode;
  title: ReactNode;
  /** One line of facts below the title. */
  meta?: ReactNode;
  /** Content at the right end, for example a filter. */
  children?: ReactNode;
}

/** Title block at the top of a page. */
export function PageHeader({ eyebrow, title, meta, children }: PageHeaderProps) {
  return (
    <header className={styles.header}>
      <div className={styles.text}>
        {eyebrow ? <div className={styles.eyebrow}>{eyebrow}</div> : null}
        <h1 className={styles.title}>{title}</h1>
        {meta ? <div className={styles.meta}>{meta}</div> : null}
      </div>
      {children ? <div className={styles.side}>{children}</div> : null}
    </header>
  );
}
