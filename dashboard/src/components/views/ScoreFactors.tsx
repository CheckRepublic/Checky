import { InfoTip } from "@/components/InfoTip";
import { topList } from "@/lib/chartSummary";
import { FACTORS, type Factor } from "@/lib/findings";
import { formatScore } from "@/lib/scoreBand";
import { cn } from "@/lib/utils";

interface ScoreFactorsProps {
  factors: Partial<Record<Factor, number>>;
  /** Factors that could not be computed. They hold the default value and are drawn hatched. */
  missing?: readonly string[];
  score?: number | null;
  /** "bars": four slim labelled bars for a list row. "rows": one labelled row per factor with its value. */
  layout?: "bars" | "rows";
  /** With "rows": says below each name how the factor is computed. */
  explain?: boolean;
}

const clamp = (value: number): number => Math.max(0, Math.min(1, value));
const percent = (value: number | undefined): string => `${Math.round(clamp(value ?? 0) * 100)}%`;

/** How each factor is computed, as stated in config/ranking.yaml. */
export const FACTOR_MEANING: Record<Factor, string> = {
  severity: "fixed value of the detector",
  reach: "percentile of the files that depend on the place",
  activity: "percentile of the commits to the files in the twelve months before the snapshot",
  confidence: "share of the edges that were resolved through an import",
};

const capitalize = (text: string): string => text.charAt(0).toUpperCase() + text.slice(1);

// A factor without a measurement is hatched, so a default value never reads as a measured one.
const HATCHED = "bg-[repeating-linear-gradient(135deg,var(--color-faint)_0_2px,transparent_2px_4px)]";

/** The fill of one factor bar, hatched for a default value. Put it in a track that sets height and background. */
export function Fill({ value, isMissing }: { value: number | undefined; isMissing: boolean }) {
  return <i className={cn("block h-full min-w-px rounded-full", isMissing ? HATCHED : "bg-chart-1")} style={{ width: percent(value) }} />;
}

/** Why a finding has its rank: score = severity x reach x activity x confidence. A measurement, so it uses the data colour. */
export function ScoreFactors({ factors, missing = [], score, layout = "bars", explain = false }: ScoreFactorsProps) {
  const present = FACTORS.filter((factor) => typeof factors[factor] === "number");
  if (present.length === 0) return <span className="text-xs text-faint">no score</span>;

  if (layout === "bars") {
    const label = FACTORS.map(
      (factor) => `${factor} ${factors[factor]?.toFixed(2) ?? "not set"}${missing.includes(factor) ? " (default, not measured)" : ""}`,
    ).join(", ");
    return (
      <span
        className="inline-grid grid-cols-[auto_3rem] items-center gap-x-2 gap-y-1"
        role="img"
        aria-label={label}
        title={label}
        data-checky-data={`score factors, largest first: ${topList(present.map((factor) => ({ name: factor, value: factors[factor] ?? 0 })), FACTORS.length, (value) => value.toFixed(2))}`}
      >
        {FACTORS.map((factor) => {
          const isMissing = missing.includes(factor);
          return (
            <span key={factor} className="contents">
              <span className={cn("text-xs leading-none text-muted-foreground", isMissing && "text-faint underline decoration-dotted underline-offset-2")}>
                {capitalize(factor)}
              </span>
              <span className="flex h-1 overflow-hidden rounded-full bg-border">
                <Fill value={factors[factor]} isMissing={isMissing} />
              </span>
            </span>
          );
        })}
      </span>
    );
  }

  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,max-content)_minmax(60px,1fr)_max-content] items-center gap-x-3 gap-y-2">
      {FACTORS.map((factor) => {
        const value = factors[factor];
        const isMissing = missing.includes(factor);
        return (
          <div key={factor} className="col-span-3 grid grid-cols-subgrid items-center">
            <span className="flex max-w-[34ch] flex-col text-[13px] text-foreground" title={explain ? undefined : FACTOR_MEANING[factor]}>
              {capitalize(factor)}
              {explain ? <span className="text-xs leading-snug text-muted-foreground">{FACTOR_MEANING[factor]}</span> : null}
              {isMissing ? <span className="text-xs leading-snug text-faint">not measured, default value</span> : null}
            </span>
            <span className="flex h-1.5 overflow-hidden rounded-full bg-border">
              <Fill value={value} isMissing={isMissing} />
            </span>
            <span className="text-right font-mono text-[13px] text-muted-foreground tabular-nums">{typeof value === "number" ? value.toFixed(2) : "not set"}</span>
          </div>
        );
      })}
      {typeof score === "number" ? (
        <div className="col-span-3 grid grid-cols-subgrid items-center border-t border-border pt-2">
          <span className="flex items-center gap-1 text-[13px] font-semibold text-foreground">
            Score
            <InfoTip label="How the score is computed">
              <span className="flex flex-col gap-1">
                <span>score = severity × reach × activity × confidence</span>
                {explain
                  ? null
                  : FACTORS.map((factor) => (
                      <span key={factor}>
                        {capitalize(factor)}: {FACTOR_MEANING[factor]}.
                      </span>
                    ))}
              </span>
            </InfoTip>
          </span>
          <span />
          <span className="text-right font-mono text-[13px] font-semibold text-foreground tabular-nums">{formatScore(score)}</span>
        </div>
      ) : null}
    </div>
  );
}
