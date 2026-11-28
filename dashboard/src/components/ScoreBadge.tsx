import { formatScore, scoreBand } from "@/lib/scoreBand";
import { cn } from "@/lib/utils";

interface ScoreBadgeProps {
  score: number;
  /** "end" for the top right corner of a card, "start" when it sits in a line of text. Default: end. */
  align?: "start" | "end";
  className?: string;
}

/**
 * The score of a finding as the key figure of a result card: a grey prefix, the number, and the band word
 * from src/lib/scoreBand under it. Check24 puts a square rating badge next to the title as well, but that
 * square would repeat this same number, so the word stands here instead.
 */
export function ScoreBadge({ score, align = "end", className }: ScoreBadgeProps) {
  const band = scoreBand(score);
  return (
    <span className={cn("inline-flex shrink-0 flex-col", align === "end" ? "items-end text-right" : "items-start", className)}>
      <span className="inline-flex items-baseline gap-1.5 whitespace-nowrap">
        <span className="text-sm text-muted-foreground">Score</span>
        <span className="text-[28px] leading-none font-normal text-foreground tabular-nums">{formatScore(score)}</span>
      </span>
      {band ? <span className="mt-1 text-base leading-tight font-semibold whitespace-nowrap text-chart-1">{band.label}</span> : null}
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
