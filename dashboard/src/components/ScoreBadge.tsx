import { cn } from "@/lib/utils";

interface ScoreBadgeProps {
  /** Already formatted, for example "0.69". */
  value: string;
  label?: string;
  size?: "sm" | "md";
  className?: string;
}

/** The score of a finding, shaped like the rating badge on a Check24 result card. */
export function ScoreBadge({ value, label = "score", size = "md", className }: ScoreBadgeProps) {
  return (
    <span
      className={cn(
        // primary-foreground flips with the theme together with chart-1, so the numeral stays readable in dark.
        "inline-flex shrink-0 flex-col items-center justify-center rounded-lg bg-chart-1 text-primary-foreground",
        size === "md" ? "min-w-16 px-3 py-1.5" : "min-w-12 px-2 py-1",
        className,
      )}
    >
      <span className={cn("font-mono leading-tight font-bold tabular-nums", size === "md" ? "text-lg" : "text-sm")}>{value}</span>
      {label ? <span className="text-[11px] leading-tight opacity-80">{label}</span> : null}
    </span>
  );
}

interface RankNumeralProps {
  rank: number | string;
  size?: "sm" | "md";
  className?: string;
}

/** The position of a finding in the ranking, in the navy data colour. */
export function RankNumeral({ rank, size = "md", className }: RankNumeralProps) {
  return (
    <span
      aria-label={`Rank ${rank}`}
      className={cn("shrink-0 text-right font-bold text-chart-1 tabular-nums", size === "md" ? "w-9 text-[28px] leading-none" : "w-7 text-xl leading-none", className)}
    >
      {rank}
    </span>
  );
}
