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

/**
 * The score as a rating card ("Checky Score"), for the head of a finding page and the finding cards: the name, the number large, and the band word
 * in a dark band at the foot, like the rating squares on comparison sites. Lists keep ScoreBadge.
 */
export function ScoreCard({ score, size = "md", className }: { score: number; size?: "sm" | "md"; className?: string }) {
  const band = scoreBand(score);
  const sm = size === "sm";
  return (
    <span
      className={cn("flex shrink-0 flex-col overflow-hidden rounded-lg border-2 border-foreground bg-card text-center text-foreground", sm ? "w-20" : "w-28", className)}
      role="img"
      aria-label={`Checky Score ${formatScore(score)}${band ? `, ${band.label}` : ""}`}
    >
      <span className={cn("leading-none font-extrabold tracking-wide uppercase italic", sm ? "pt-1 text-[11px]" : "pt-1.5 text-[13px]")}>Checky</span>
      <span className={cn("leading-tight", sm ? "text-[11px]" : "text-sm")}>Score</span>
      <span className={cn("py-1 leading-none font-extrabold tabular-nums", sm ? "text-[22px]" : "text-[34px]")}>{formatScore(score)}</span>
      {band ? <span className={cn("bg-foreground font-bold whitespace-nowrap text-background", sm ? "py-0.5 text-[11px]" : "py-1 text-sm")}>{band.label}</span> : null}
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
      className={cn("shrink-0 text-right font-bold text-chart-1 tabular-nums", size === "md" ? "min-w-9 text-[28px] leading-none" : "min-w-7 text-xl leading-none", className)}
    >
      {rank}
    </span>
  );
}
