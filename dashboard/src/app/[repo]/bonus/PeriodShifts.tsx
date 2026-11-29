import { Fold } from "@/components/Fold";
import { IndexedChart } from "@/components/IndexedChart";
import { OverTime } from "@/components/OverTime";
import { PairBars, PairBarsGroup } from "@/components/PairBars";
import { changeText, deltaText, isLevel, shiftSummary, valueText, type Shift } from "@/lib/cohort";
import type { Changepoint, TrendSeries } from "@/lib/drift";
import { indexedLines, MIN_INDEX_LINES } from "@/lib/indexed";

/** Fewer snapshots than this make no line worth drawing, so the size is shown as two bars instead. */
const MIN_SNAPSHOTS = 3;

const HINT: Record<string, string> = {
  changes_per_month: "merged changes per month of each period",
  median_files_per_change: "half of the changes touch this many files or fewer",
  share_multi_module: "share of the changes in each period, 0 to 100%",
};

/** The scale of one pair: shares on 0..1 so a few points never fill the track, any other measure on its larger value. */
const scaleOf = (shift: Shift) => (shift.share ? 1 : Math.max(shift.before ?? 0, shift.after ?? 0));

/** "+29%", "+21 points" or "about level". A median moves by a file or two, which its two bars already say. */
function deltaOf(shift: Shift): string | undefined {
  if (shift.before === null || shift.after === null) return undefined;
  if (isLevel(shift)) return "about level";
  return shift.kind === "absolute" ? undefined : deltaText(shift);
}

/**
 * The change measures of the two periods as paired bars. Only rates, medians and shares: the periods differ
 * in length, so their counts of changes would compare months, not ways of working.
 */
export function PeriodShifts({ shifts, month }: { shifts: readonly Shift[]; month: string }) {
  const known = shifts.filter((shift) => shift.before !== null || shift.after !== null);
  if (known.length === 0) return null;
  return (
    <PairBarsGroup className="lg:grid-cols-3">
      {known.map((shift) => (
        <PairBars
          key={shift.id}
          label={shift.label}
          hint={HINT[shift.id]}
          max={scaleOf(shift)}
          delta={deltaOf(shift)}
          summary={shiftSummary([shift])}
          bars={[
            { label: `Before ${month}`, value: shift.before, text: shift.before === null ? "not stated" : valueText(shift, shift.before), tone: "compare" },
            { label: `Since ${month}`, value: shift.after, text: shift.after === null ? "not stated" : valueText(shift, shift.after), tone: "main" },
          ]}
        />
      ))}
    </PairBarsGroup>
  );
}

interface GrowthProps {
  repo: string;
  series: readonly TrendSeries[];
  /** The metrics the indexed chart may set on one plot, each relative to `baseline`. */
  indexSeries: readonly TrendSeries[];
  changepoints: readonly Changepoint[];
  cutoff: string;
  /** The snapshot of the period before, which every caption measures from. */
  baseline?: string;
  /** Size at the two snapshots, drawn when the export has too few snapshots for a line. */
  sizes: readonly Shift[];
  labels: { before: string; after: string };
  /** False when the periods are not compared: then no bars and no change are drawn for the two snapshots either. */
  comparable: boolean;
}

/** Whether the export holds enough snapshots for lines. The panel's own text depends on it, so the page asks too. */
export const drawsOverTime = (series: readonly TrendSeries[]) => Math.max(0, ...series.map((entry) => entry.points.length)) >= MIN_SNAPSHOTS;

/**
 * Size of the code at every snapshot across the cutoff, on a zero axis. A line shows when the growth
 * happened; two points would put a jump that came late in the period at the cutoff.
 */
export function Growth({ repo, series, indexSeries, changepoints, cutoff, baseline, sizes, labels, comparable }: GrowthProps) {
  if (drawsOverTime(series)) {
    // An index of a base that is not comparable (a repository that barely existed before) would be a ratio of noise.
    const lines = comparable && baseline ? indexedLines(indexSeries, baseline) : [];
    const indexed = baseline && lines.length >= MIN_INDEX_LINES;
    // The small charts scale with their column, labels included, so the columns keep each chart near the
    // 300 units OverTime draws in: two and the legend on a tablet, three on a laptop, three and the legend
    // on a wide screen. A free fourth column would otherwise stretch the three to half again their size.
    const small = (
      <OverTime
        repo={repo}
        series={series}
        changepoints={changepoints}
        cutoff={cutoff}
        zero
        baseline={baseline}
        gridClassName="grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4"
        legendCellClassName="sm:flex-col sm:gap-y-2 sm:pt-12 lg:col-span-3 lg:flex-row lg:pt-0 xl:col-span-1 xl:flex-col xl:pt-12"
      />
    );
    if (!indexed) return small;
    // The indexed chart already draws these measures; their own scales are a second look, not a second message.
    return (
      <div className="flex min-w-0 flex-col gap-4">
        <IndexedChart lines={lines} baseLabel={baseline} cutoff={cutoff} changepoints={changepoints} />
        <Fold summary="Each measure on its own scale" count={series.length}>
          {small}
        </Fold>
      </div>
    );
  }

  const known = sizes.filter((shift) => shift.before !== null && shift.after !== null);
  if (!comparable || known.length === 0) {
    return <p className="text-[13px] text-muted-foreground">The export holds too few snapshots to draw the size of the code over time{comparable ? ", and the report states no size at its two snapshots" : ""}.</p>;
  }
  return (
    <>
      <p className="text-[13px] text-muted-foreground">
        The export holds too few snapshots for a line, so the size is shown at {labels.before} and at {labels.after}. Each is a count at one point in time.
      </p>
      <PairBarsGroup className="lg:grid-cols-3">
        {known.map((shift) => (
          <PairBars
            key={shift.id}
            label={shift.label}
            hint={`at ${labels.before} and at ${labels.after}`}
            max={scaleOf(shift)}
            delta={isLevel(shift) ? "about level" : changeText(shift.before, shift.after)}
            summary={shiftSummary([shift])}
            bars={[
              { label: labels.before, value: shift.before, text: valueText(shift, shift.before), tone: "compare" },
              { label: labels.after, value: shift.after, text: valueText(shift, shift.after), tone: "main" },
            ]}
          />
        ))}
      </PairBarsGroup>
    </>
  );
}
