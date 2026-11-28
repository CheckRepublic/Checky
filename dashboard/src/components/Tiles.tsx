import type { ReactNode } from "react";

import styles from "./Tiles.module.css";

export interface TileItem {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
}

/** A row of key figures above the panels of a page. */
export function Tiles({ items }: { items: readonly TileItem[] }) {
  return (
    <dl className={styles.tiles}>
      {items.map((item) => (
        <div key={item.label} className={styles.tile}>
          <dt className={styles.label}>{item.label}</dt>
          <dd className={styles.value}>{item.value}</dd>
          {item.hint ? <dd className={styles.hint}>{item.hint}</dd> : null}
        </div>
      ))}
    </dl>
  );
}
