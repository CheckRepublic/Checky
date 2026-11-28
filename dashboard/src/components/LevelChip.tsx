import { LEVEL_HINT, LEVEL_NAME } from "@/lib/levels";
import type { Level } from "@/lib/types";

import styles from "./LevelChip.module.css";

interface LevelChipProps {
  level: Level;
  /** Also shows the name of the level, for example "E2 Signal". */
  withName?: boolean;
}

const RUNGS: readonly Level[] = [0, 1, 2, 3, 4];

/** Level of a note, E0 to E4. The bars fill up with the level of abstraction. */
export function LevelChip({ level, withName = false }: LevelChipProps) {
  return (
    <span className={styles.level} title={`E${level} ${LEVEL_NAME[level]}: ${LEVEL_HINT[level]}`}>
      <span className={styles.bars} aria-hidden="true">
        {RUNGS.map((rung) => (
          <i key={rung} className={rung <= level ? styles.on : undefined} />
        ))}
      </span>
      <span>
        E{level}
        {withName ? ` ${LEVEL_NAME[level]}` : ""}
      </span>
    </span>
  );
}
