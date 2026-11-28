import styles from "./KindChip.module.css";

/** Kind of a note, for example "finding.ranked". */
export function KindChip({ kind }: { kind: string }) {
  return (
    <span className={styles.kind} title={`Kind: ${kind}`}>
      {kind}
    </span>
  );
}
