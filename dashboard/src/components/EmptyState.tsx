import type { ReactNode } from "react";

import type { MascotMood } from "@/lib/mascot";

import styles from "./EmptyState.module.css";
import { Mascot } from "./Mascot";

interface EmptyStateProps {
  title: string;
  /** What is missing and what to do next. */
  children?: ReactNode;
  /** A shell command that creates the missing data. */
  command?: string;
  mood?: MascotMood;
}

/** Shown where a page has no data yet. Says what is missing and how to get it. Checky sleeps by default. */
export function EmptyState({ title, children, command, mood = "sleepy" }: EmptyStateProps) {
  return (
    <div className={styles.empty}>
      <Mascot mood={mood} size={72} />
      <div className={styles.text}>
        <h2 className={styles.title}>{title}</h2>
        {children ? <div className={styles.body}>{children}</div> : null}
        {command ? <code className={styles.command}>{command}</code> : null}
      </div>
    </div>
  );
}
