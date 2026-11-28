import { AppLink } from "./AppLink";
import styles from "./Segmented.module.css";

interface SegmentedProps {
  /** What the switch chooses, for example "Pair". */
  label: string;
  options: readonly { label: string; href: string; active: boolean; title?: string }[];
}

/** A row of links of which one is active, for example the pair of snapshots. The choice lives in the URL. */
export function Segmented({ label, options }: SegmentedProps) {
  return (
    <nav className={styles.segmented} aria-label={label}>
      <span className={styles.label}>{label}</span>
      <div className={styles.options}>
        {options.map((option) => (
          <AppLink key={option.href} href={option.href} scroll={false} className={styles.option} aria-current={option.active ? "true" : undefined} title={option.title}>
            {option.label}
          </AppLink>
        ))}
      </div>
    </nav>
  );
}
