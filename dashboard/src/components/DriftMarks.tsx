import { githubUrl, lineRange } from "@/lib/format";
import type { CodeLocation } from "@/lib/payload";

import { Chip } from "./Chip";
import styles from "./DriftMarks.module.css";

const DIRECTION_TONE = { worse: "out", better: "core", neutral: "neutral" } as const;

/** Direction of a drift item, read from the measurement alone. */
export function DirectionMark({ direction }: { direction: "worse" | "better" | "neutral" }) {
  return (
    <Chip tone={DIRECTION_TONE[direction]} title={direction === "neutral" ? "A measurement without a direction" : `The measurement got ${direction}`}>
      <i className={`${styles.glyph} ${styles[direction]}`} aria-hidden="true" />
      {direction}
    </Chip>
  );
}

/** A share from 0 to 1 as a percentage that never rounds a small share down to zero. */
export function sharePercent(value: number): string {
  const percent = Math.max(0, value) * 100;
  if (percent === 0) return "0%";
  if (percent < 0.1) return "<0.1%";
  return `${percent >= 10 ? percent.toFixed(0) : percent.toFixed(1)}%`;
}

/** Size of a drift item: the share of the later system it touches. A plain score from 0 to 1 is shown as it is. */
export function Magnitude({ value, score = false }: { value: number; score?: boolean }) {
  const share = Math.max(0, Math.min(1, value));
  return (
    <span className={styles.magnitude} title={score ? "Score from 0 to 1" : "Share of the later system this difference touches"}>
      <span className={styles.track}>
        <i style={{ width: `${Math.round(share * 100)}%` }} />
      </span>
      <span className={styles.number}>{score ? value.toFixed(2) : sharePercent(value)}</span>
    </span>
  );
}

const VERDICT_DOT: Record<string, string> = {
  intended: "intended",
  incidental: "incidental",
  against_goal: "against",
  goal_unknown: "unknown",
};

/** Verdict of the decision model on one drift item. Dashed: decision-model output. */
export function VerdictChip({ value, label, confidence }: { value: string; label: string; confidence?: number | null }) {
  return (
    <Chip tone="dm" title="Verdict of the decision model, not a measurement">
      <i className={`${styles.dot} ${styles[VERDICT_DOT[value] ?? "unknown"]}`} aria-hidden="true" />
      {label}
      {confidence != null ? <span className={styles.confidence}>{confidence.toFixed(2)}</span> : null}
    </Chip>
  );
}

export function ModuleList({ modules, max = 6 }: { modules: readonly string[]; max?: number }) {
  if (modules.length === 0) return <span className="faint">repo</span>;
  return (
    <span className={styles.modules}>
      {modules.slice(0, max).map((module) => (
        <span key={module} className={styles.module}>
          {module}
        </span>
      ))}
      {modules.length > max ? <span className="faint">+{modules.length - max}</span> : null}
    </span>
  );
}

interface LocationListProps {
  locations: readonly CodeLocation[];
  /** "owner/name" on GitHub. */
  github?: string;
  /** Commit the lines belong to. */
  commit?: string;
  max?: number;
}

/** Code places of a note: path and lines, each one a link to the lines on GitHub. */
export function LocationList({ locations, github, commit, max = 3 }: LocationListProps) {
  if (locations.length === 0) return <span className="faint">none</span>;
  return (
    <ul className={styles.locations}>
      {locations.slice(0, max).map((location, index) => {
        const url = githubUrl(github, { commit, path: location.path, start: location.start, end: location.end });
        const name = location.path.split("/").at(-1) ?? location.path;
        const text = `${name}${location.start != null ? ` ${lineRange(location.start, location.end)}` : ""}`;
        return (
          <li key={`${location.path}:${location.start}:${index}`} title={`${location.path}${location.role ? `: ${location.role}` : ""}`}>
            {url ? (
              <a href={url} target="_blank" rel="noreferrer" className={styles.location}>
                {text}
              </a>
            ) : (
              <span className={styles.location}>{text}</span>
            )}
            {location.role ? <span className={styles.role}>{location.role}</span> : null}
          </li>
        );
      })}
      {locations.length > max ? <li className="faint">+{locations.length - max} more</li> : null}
    </ul>
  );
}
