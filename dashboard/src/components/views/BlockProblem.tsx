import { Mascot } from "../Mascot";

import styles from "./views.module.css";

interface BlockProblemProps {
  /** Name of the component as the spec wrote it. */
  component: string;
  /** "unknown": the catalog has no such component. "invalid": the block cannot be drawn. */
  kind: "unknown" | "invalid";
  reason?: string;
}

/** The visible box in place of a block that cannot be drawn. The rest of the view stays. */
export function BlockProblem({ component, kind, reason }: BlockProblemProps) {
  return (
    <div className={styles.problem} role="note">
      <Mascot mood="oops" size={36} />
      <div className={styles.problemBody}>
        <span className={styles.problemTitle}>
          {kind === "unknown" ? "Unknown component" : "Block not drawn"}
          <code>{component || "(no name)"}</code>
        </span>
        <span className={styles.problemReason}>
          {reason ?? (kind === "unknown" ? "The view catalog has no component with this name. The block is skipped." : "The block of the view spec cannot be used.")}
        </span>
      </div>
    </div>
  );
}
