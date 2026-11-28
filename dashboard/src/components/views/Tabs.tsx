"use client";

import { useId, useState, type KeyboardEvent, type ReactNode } from "react";

import styles from "./Tabs.module.css";

interface TabsProps {
  /** Title and the already rendered content of every tab. */
  tabs: readonly { title: string; content: ReactNode }[];
}

/** Tabs of a view. All panels are rendered on the server; the browser only switches between them. */
export function Tabs({ tabs }: TabsProps) {
  const [active, setActive] = useState(0);
  const base = useId();
  if (tabs.length === 0) return null;

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (step === 0) return;
    event.preventDefault();
    const next = (active + step + tabs.length) % tabs.length;
    setActive(next);
    document.getElementById(`${base}-tab-${next}`)?.focus();
  };

  return (
    <div className={styles.tabs}>
      <div className={styles.list} role="tablist" onKeyDown={onKeyDown}>
        {tabs.map((tab, index) => (
          <button
            key={index}
            type="button"
            role="tab"
            id={`${base}-tab-${index}`}
            aria-selected={index === active}
            aria-controls={`${base}-panel-${index}`}
            tabIndex={index === active ? 0 : -1}
            className={styles.tab}
            onClick={() => setActive(index)}
          >
            {tab.title}
          </button>
        ))}
      </div>
      {tabs.map((tab, index) => (
        <div key={index} role="tabpanel" id={`${base}-panel-${index}`} aria-labelledby={`${base}-tab-${index}`} hidden={index !== active} className={styles.panel}>
          {tab.content}
        </div>
      ))}
    </div>
  );
}
