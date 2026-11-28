import type { ReactNode } from "react";

import styles from "./Chip.module.css";

export type ChipTone = "neutral" | "det" | "llm" | "dm" | "core" | "bonus" | "out";

interface ChipProps {
  tone?: ChipTone;
  title?: string;
  children: ReactNode;
}

/** Small mono label. The tone "dm" is drawn dashed: it marks a decision model. */
export function Chip({ tone = "neutral", title, children }: ChipProps) {
  return (
    <span className={`${styles.chip} ${styles[tone]}`} title={title}>
      {children}
    </span>
  );
}
