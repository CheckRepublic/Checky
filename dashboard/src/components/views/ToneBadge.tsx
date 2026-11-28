import type { ReactNode } from "react";

import styles from "./ToneBadge.module.css";

export type BadgeTone = "red" | "warn" | "green" | "muted";

interface ToneBadgeProps {
  /** How urgent the thing is. This scale is separate from the colours that say who wrote a note. */
  tone: BadgeTone;
  title?: string;
  children: ReactNode;
}

/** A count or a short word on the urgency scale: red, orange, green, grey. */
export function ToneBadge({ tone, title, children }: ToneBadgeProps) {
  return (
    <span className={`${styles.badge} ${styles[tone]}`} title={title}>
      {children}
    </span>
  );
}
