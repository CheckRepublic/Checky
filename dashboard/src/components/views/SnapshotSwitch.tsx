import { AppLink } from "@/components/AppLink";
import { formatDate, shortCommit } from "@/lib/format";
import type { Snapshot } from "@/lib/types";

import styles from "./SnapshotSwitch.module.css";

interface SnapshotSwitchProps {
  snapshots: readonly Snapshot[];
  /** Label of the snapshot the page shows. */
  current: string | undefined;
  /** Address of the same page for another snapshot. */
  hrefFor: (label: string) => string;
}

/** Chooses the analysed state of the code, for example t0 or head. Hidden when there is only one. */
export function SnapshotSwitch({ snapshots, current, hrefFor }: SnapshotSwitchProps) {
  if (snapshots.length < 2) return null;
  return (
    <nav className={styles.switch} aria-label="Snapshot">
      <span className={styles.label}>Snapshot</span>
      <div className={styles.options}>
        {snapshots.map((snapshot) => (
          <AppLink
            key={snapshot.frame || snapshot.label}
            href={hrefFor(snapshot.label)}
            scroll={false}
            className={styles.option}
            aria-current={snapshot.label === current ? "true" : undefined}
            title={`Commit ${shortCommit(snapshot.commit)} of ${formatDate(snapshot.date)}`}
          >
            {snapshot.label}
            <span className={styles.date}>{formatDate(snapshot.date)}</span>
          </AppLink>
        ))}
      </div>
    </nav>
  );
}
