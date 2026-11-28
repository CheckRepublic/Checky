import type { ReactNode } from "react";

import styles from "./ModelBlock.module.css";

interface ModelBlockProps {
  /** Who wrote the text: an LLM (amber) or a decision model (grey, dashed). */
  source: "llm" | "dm";
  /** What the text is, for example "Interpretation". */
  label: string;
  /** Name of the model, from the payload of the note. */
  model?: string | null;
  /** Chips at the right end of the header, for example the verdict. */
  aside?: ReactNode;
  children: ReactNode;
}

/** Frame for everything a model wrote, so it is never mistaken for a measurement. */
export function ModelBlock({ source, label, model, aside, children }: ModelBlockProps) {
  return (
    <div className={`${styles.block} ${styles[source]}`}>
      <div className={styles.head}>
        <span className={styles.badge}>{source === "llm" ? "LLM" : "decision model"}</span>
        <span className={styles.label}>{label}</span>
        {model ? <span className={styles.model}>{model}</span> : null}
        {aside ? <span className={styles.aside}>{aside}</span> : null}
      </div>
      <div className={styles.body}>{children}</div>
    </div>
  );
}
