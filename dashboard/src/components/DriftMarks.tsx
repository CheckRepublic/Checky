import { ToneBadge, type BadgeTone } from "@/components/views/ToneBadge";
import { githubUrl, lineRange } from "@/lib/format";
import type { CodeLocation } from "@/lib/payload";
import { cn } from "@/lib/utils";

const DIRECTION_TONE: Record<"worse" | "better" | "neutral", BadgeTone> = { worse: "red", better: "green", neutral: "muted" };

/** Direction of a drift item, read from the measurement alone. */
export function DirectionMark({ direction }: { direction: "worse" | "better" | "neutral" }) {
  return (
    <ToneBadge
      tone={DIRECTION_TONE[direction]}
      data-checky-tone={direction === "neutral" ? "same" : direction}
      title={direction === "neutral" ? "A measurement without a direction" : `The measurement got ${direction}`}
    >
      {direction}
    </ToneBadge>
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
export function Magnitude({ value, score = false, label }: { value: number; score?: boolean; /** Short visible name of the number, after it. */ label?: string }) {
  const share = Math.max(0, Math.min(1, value));
  return (
    <span className="inline-flex items-center gap-2" title={score ? "Score from 0 to 1" : "Share of the later system this difference touches"}>
      <span className="h-1.5 w-12 shrink-0 overflow-hidden rounded-full bg-muted shadow-[inset_0_0_0_1px_var(--border)]">
        <i className="block h-full min-w-0.5 rounded-full bg-chart-1" style={{ width: `${Math.round(share * 100)}%` }} />
      </span>
      <span className="font-mono text-xs text-foreground tabular-nums">{score ? value.toFixed(2) : sharePercent(value)}</span>
      {label ? <span className="-ml-1 text-xs text-muted-foreground">{label}</span> : null}
    </span>
  );
}

const UNKNOWN_TONE = { text: "text-muted-foreground", dot: "border-[1.5px] border-current" };
const VERDICT_TONE: Record<string, { text: string; dot: string }> = {
  intended: { text: "text-success", dot: "bg-current" },
  against_goal: { text: "text-destructive", dot: "bg-current" },
  incidental: { text: "text-muted-foreground", dot: "bg-current" },
  goal_unknown: UNKNOWN_TONE,
};

/**
 * Verdict of the decision model on one drift item, as coloured text after a dot. A hollow dot means
 * the model could not tell the goal; colour is kept for the two verdicts that say something.
 */
export function VerdictChip({ value, label, confidence }: { value: string; label: string; confidence?: number | null }) {
  const tone = VERDICT_TONE[value] ?? UNKNOWN_TONE;
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-[13px] font-medium whitespace-nowrap", tone.text)} title="Verdict of the decision model, not a measurement">
      <span className={cn("size-1.5 shrink-0 rounded-full", tone.dot)} aria-hidden="true" />
      {label}
      {confidence != null ? <span className="font-mono text-xs font-normal text-faint tabular-nums">{confidence.toFixed(2)}</span> : null}
    </span>
  );
}

export function ModuleList({ modules, max = 6 }: { modules: readonly string[]; max?: number }) {
  if (modules.length === 0) return <span className="text-faint">repo</span>;
  return (
    <span className="inline-flex flex-wrap gap-x-2 gap-y-0.5 font-mono text-xs text-muted-foreground">
      {modules.slice(0, max).map((module) => (
        <span key={module} className="whitespace-nowrap">
          {module}
        </span>
      ))}
      {modules.length > max ? <span className="text-faint">+{modules.length - max}</span> : null}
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
  if (locations.length === 0) return <span className="text-faint">none</span>;
  return (
    <ul className="m-0 flex list-none flex-col gap-1 p-0 text-xs">
      {locations.slice(0, max).map((location, index) => {
        const url = githubUrl(github, { commit, path: location.path, start: location.start, end: location.end });
        const name = location.path.split("/").at(-1) ?? location.path;
        const text = `${name}${location.start != null ? ` ${lineRange(location.start, location.end)}` : ""}`;
        return (
          <li key={`${location.path}:${location.start}:${index}`} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5" title={`${location.path}${location.role ? `: ${location.role}` : ""}`}>
            {url ? (
              <a href={url} target="_blank" rel="noreferrer" className="font-mono text-xs [overflow-wrap:anywhere]">
                {text}
              </a>
            ) : (
              <span className="font-mono text-xs [overflow-wrap:anywhere]">{text}</span>
            )}
            {location.role ? <span className="text-faint">{location.role}</span> : null}
          </li>
        );
      })}
      {locations.length > max ? <li className="text-faint">+{locations.length - max} more</li> : null}
    </ul>
  );
}
