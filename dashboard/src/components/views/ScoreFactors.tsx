import { FACTORS, type Factor } from "@/lib/findings";

import styles from "./ScoreFactors.module.css";

interface ScoreFactorsProps {
  factors: Partial<Record<Factor, number>>;
  /** Factors that could not be computed. They hold the default value and are drawn hatched. */
  missing?: readonly string[];
  score?: number | null;
  /** "bars": four small columns for a table row. "rows": one labelled row per factor. */
  layout?: "bars" | "rows";
  /** With "rows": says below each name how the factor is computed. */
  explain?: boolean;
}

const clamp = (value: number): number => Math.max(0, Math.min(1, value));

/** How each factor is computed, as stated in config/ranking.yaml. */
export const FACTOR_MEANING: Record<Factor, string> = {
  severity: "fixed value of the detector",
  reach: "percentile of the files that depend on the place",
  activity: "percentile of the commits to the files in the twelve months before the snapshot",
  confidence: "share of the edges that were resolved through an import",
};

/** Why a finding has its rank: score = severity x reach x activity x confidence. A measurement, so it is blue. */
export function ScoreFactors({ factors, missing = [], score, layout = "bars", explain = false }: ScoreFactorsProps) {
  const present = FACTORS.filter((factor) => typeof factors[factor] === "number");
  const absent = missing.filter((name) => (FACTORS as readonly string[]).includes(name));
  if (present.length === 0) return <span className="faint">no score</span>;

  if (layout === "bars") {
    const label = FACTORS.map(
      (factor) => `${factor} ${factors[factor]?.toFixed(2) ?? "not set"}${missing.includes(factor) ? " (default, not measured)" : ""}`,
    ).join(", ");
    return (
      <span className={styles.group}>
        <span className={styles.bars} role="img" aria-label={label} title={label}>
          {FACTORS.map((factor) => (
            <span key={factor} className={styles.column}>
              <span className={styles.well}>
                <i
                  className={missing.includes(factor) ? styles.missing : undefined}
                  style={{ height: `${Math.round(clamp(factors[factor] ?? 0) * 100)}%` }}
                />
              </span>
              <span className={styles.letter}>{factor[0]}</span>
            </span>
          ))}
        </span>
        {absent.length > 0 ? (
          <span className={styles.hint} title="The factor could not be computed. The default value was used.">
            {absent.join(", ")} missing
          </span>
        ) : null}
      </span>
    );
  }

  return (
    <div className={styles.rows}>
      {FACTORS.map((factor) => {
        const value = factors[factor];
        const isMissing = missing.includes(factor);
        return (
          <div key={factor} className={styles.row}>
            <span className={styles.name} title={FACTOR_MEANING[factor]}>
              {factor}
              {explain ? <span className={styles.meaning}>{FACTOR_MEANING[factor]}</span> : null}
              {isMissing ? <span className={styles.default}>not measured, default value</span> : null}
            </span>
            <span className={styles.track}>
              <i className={isMissing ? styles.missing : undefined} style={{ width: `${Math.round(clamp(value ?? 0) * 100)}%` }} />
            </span>
            <span className={styles.value}>{typeof value === "number" ? value.toFixed(2) : "not set"}</span>
          </div>
        );
      })}
      {typeof score === "number" ? (
        <div className={`${styles.row} ${styles.total}`}>
          <span className={styles.name}>score</span>
          <span className={styles.product}>product of the four</span>
          <span className={styles.value}>{score.toFixed(2)}</span>
        </div>
      ) : null}
    </div>
  );
}
