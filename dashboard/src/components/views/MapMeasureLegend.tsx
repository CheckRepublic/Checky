import { LegendItem } from "@/components/flow/Legend";
import type { MeasureView } from "@/lib/moduleFacts";

// The legend of the coloured ring: one single-hue scale from its lowest to its highest value, and the hollow
// dot of a module without a value. The same colour-mix as the dots (ModuleRing.tsx), so both themes agree.
const LOW = "color-mix(in oklab, var(--chart-1) 14%, var(--card))";

/** Items for the LegendRow under the ring. */
export function MapMeasureLegend({ measure }: { measure: MeasureView }) {
  const measured = measure.cells.filter((cell) => cell.value !== null).length;
  return (
    <>
      <LegendItem
        mark={
          <span className="inline-flex items-center gap-1.5 font-mono tabular-nums">
            {measure.low}
            <span
              role="img"
              aria-label={`${measure.label}: from ${measure.low} to ${measure.high}, ${measured} of ${measure.cells.length} modules measured`}
              data-checky-data={measure.summary}
              className="inline-block h-2.5 w-20 rounded-full ring-1 ring-chart-1/40"
              style={{ background: `linear-gradient(to right, ${LOW}, var(--chart-1))` }}
            />
            {measure.high}
          </span>
        }
      >
        {measure.label.toLowerCase()}, darker: higher
      </LegendItem>
      {measured < measure.cells.length ? (
        <LegendItem mark={<span className="inline-block size-2.5 rounded-full border-[1.5px] border-dashed border-border-strong" />}>not measured</LegendItem>
      ) : null}
    </>
  );
}
