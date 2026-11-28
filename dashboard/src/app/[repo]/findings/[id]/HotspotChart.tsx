import { formatNumber, niceTicks } from "@/components/views/values";
import { joinClauses, topList } from "@/lib/chartSummary";
import { cn } from "@/lib/utils";

import { ordinal } from "./words";

export interface HotspotPoint {
  id: string;
  /** The file name, for the label of the marked dot. */
  name: string;
  commits: number;
  complexity: number;
}

const SIZE = { width: 640, height: 280 };
const MARGIN = { top: 16, right: 20, bottom: 46, left: 52 };
const PLOT = { width: SIZE.width - MARGIN.left - MARGIN.right, height: SIZE.height - MARGIN.top - MARGIN.bottom };
/** Fewer hotspots than this make no picture worth drawing: the figures above already say it. */
const MIN_HOTSPOTS = 3;

const LABEL_CHAR = 7.3;
const LABEL_HEIGHT = 15;
const OWN_RADIUS = 7;
const DOT_RADIUS = 4;

interface LabelSpot {
  /** Top left corner of the label box. */
  x: number;
  y: number;
  /** Where the leader line meets the label, when the label sits away from the dot. */
  anchorX: number;
  anchorY: number;
  leader: boolean;
}

/**
 * Puts the name of the marked dot where it covers the fewest other dots: next to the dot first, then
 * further out with a leader line. Spots that leave the plot are skipped, so the name stays inside it.
 */
function placeLabel(cx: number, cy: number, width: number, dots: readonly (readonly [number, number])[]): LabelSpot {
  const left = MARGIN.left + 2;
  const right = MARGIN.left + PLOT.width;
  const top = MARGIN.top;
  const bottom = MARGIN.top + PLOT.height;
  const pad = DOT_RADIUS + 2;
  const covered = (x: number, y: number) =>
    dots.filter(([dx, dy]) => dx + pad > x && dx - pad < x + width && dy + pad > y && dy - pad < y + LABEL_HEIGHT).length +
    // The marked dot itself must stay visible too.
    (cx + OWN_RADIUS > x && cx - OWN_RADIUS < x + width && cy + OWN_RADIUS > y && cy - OWN_RADIUS < y + LABEL_HEIGHT ? 1 : 0);
  let best: (LabelSpot & { cost: number }) | null = null;
  for (const distance of [OWN_RADIUS + 5, 30, 56, 90]) {
    for (const [sx, sy] of [[1, -1], [1, 1], [-1, -1], [-1, 1], [0, -1], [0, 1]] as const) {
      const x = sx === 0 ? cx - width / 2 : sx > 0 ? cx + distance : cx - distance - width;
      const rise = sx === 0 ? distance : distance * 0.5;
      const y = sy < 0 ? cy - rise - LABEL_HEIGHT : cy + rise;
      if (x < left || x + width > right || y < top || y + LABEL_HEIGHT > bottom) continue;
      // Any covered dot costs more than any distance, so a clear spot always wins, the nearest clear one first.
      const cost = covered(x, y) * 1000 + distance;
      if (!best || cost < best.cost) {
        best = { x, y, anchorX: sx === 0 ? cx : sx > 0 ? x : x + width, anchorY: sy < 0 ? y + LABEL_HEIGHT : y, leader: distance > OWN_RADIUS + 5, cost };
      }
    }
    if (best && best.cost < 1000) break;
  }
  return best ?? { x: Math.max(left, Math.min(cx + OWN_RADIUS + 5, right - width)), y: Math.max(top, cy - OWN_RADIUS - 5 - LABEL_HEIGHT), anchorX: cx, anchorY: cy, leader: false };
}

const placeIn = (points: readonly HotspotPoint[], value: (point: HotspotPoint) => number, own: number): number =>
  points.filter((point) => value(point) > own).length + 1;

/**
 * The hotspot among all hotspots of its snapshot: commits in twelve months against functions plus decision
 * points (the field "complexity"), the two values the detector multiplies. Every dot is a real candidate of
 * the export.
 */
export function HotspotChart({ points, ownId, total }: { points: readonly HotspotPoint[]; ownId: string; total: number }) {
  const own = points.find((point) => point.id === ownId);
  if (!own || points.length < MIN_HOTSPOTS) return null;

  const xTicks = niceTicks(0, Math.max(...points.map((point) => point.commits)), 4);
  const yTicks = niceTicks(0, Math.max(...points.map((point) => point.complexity)), 4);
  const xMax = xTicks.at(-1) || 1;
  const yMax = yTicks.at(-1) || 1;
  const x = (value: number) => MARGIN.left + (value / xMax) * PLOT.width;
  const y = (value: number) => MARGIN.top + PLOT.height - (value / yMax) * PLOT.height;

  const changed = placeIn(points, (point) => point.commits, own.commits);
  const sized = placeIn(points, (point) => point.complexity, own.complexity);
  // An earlier snapshot keeps the values of only its first findings in the export. The others cannot be drawn.
  const group = total > points.length ? `${points.length} hotspots of this snapshot whose values are in the export (${total} in all)` : `${points.length} hotspots of this snapshot`;
  const takeaway = `${own.name} has ${formatNumber(own.commits)} commits in twelve months and ${formatNumber(own.complexity)} functions plus decision points. Of the ${group} it is the ${ordinal(changed)} by commits and the ${ordinal(sized)} by functions plus decision points.`;

  const ox = x(own.commits);
  const oy = y(own.complexity);
  const others = points.filter((point) => point.id !== ownId);
  const label = placeLabel(ox, oy, own.name.length * LABEL_CHAR, others.map((point) => [x(point.commits), y(point.complexity)] as const));

  // What Checky reads of the dots: the takeaway, then the hotspots with the most commits and the highest complexity.
  const data = joinClauses([
    takeaway.replace(/\.$/, ""),
    `most commits: ${topList(points.map((point) => ({ name: point.name, value: point.commits })), 2, formatNumber)}`,
    `most complex: ${topList(points.map((point) => ({ name: point.name, value: point.complexity })), 2, formatNumber)}`,
  ]);

  return (
    <figure className="m-0 flex min-w-0 flex-col gap-2" data-checky-data={data}>
      {/* Below about 480px the 11px labels would shrink out of reading size, so the picture scrolls instead. */}
      <div className="overflow-x-auto">
        <svg viewBox={`0 0 ${SIZE.width} ${SIZE.height}`} className="block h-auto w-full min-w-[480px] max-w-[720px]" role="img" aria-label={takeaway}>
          {yTicks.map((tick) => (
            <g key={`y${tick}`}>
              <line x1={MARGIN.left} x2={MARGIN.left + PLOT.width} y1={y(tick)} y2={y(tick)} className={cn(tick === 0 ? "stroke-border-strong" : "stroke-border")} />
              <text x={MARGIN.left - 8} y={y(tick) + 4} textAnchor="end" className="fill-muted-foreground text-[11px] tabular-nums">
                {formatNumber(tick)}
              </text>
            </g>
          ))}
          {xTicks.map((tick) => (
            <text key={`x${tick}`} x={x(tick)} y={MARGIN.top + PLOT.height + 16} textAnchor="middle" className="fill-muted-foreground text-[11px] tabular-nums">
              {formatNumber(tick)}
            </text>
          ))}
          <text x={MARGIN.left + PLOT.width / 2} y={SIZE.height - 6} textAnchor="middle" className="fill-muted-foreground text-[11px]">
            commits in the twelve months before the snapshot
          </text>
          <text transform={`translate(12 ${MARGIN.top + PLOT.height / 2}) rotate(-90)`} textAnchor="middle" className="fill-muted-foreground text-[11px]">
            functions plus decision points
          </text>
          {others.map((point) => (
            <circle key={point.id} cx={x(point.commits)} cy={y(point.complexity)} r={DOT_RADIUS} className="fill-chart-5/50 stroke-chart-5">
              <title>{`${point.name}: ${formatNumber(point.commits)} commits, ${formatNumber(point.complexity)} functions plus decision points`}</title>
            </circle>
          ))}
          {label.leader ? <line x1={ox} y1={oy} x2={label.anchorX} y2={label.anchorY} className="stroke-foreground" strokeWidth={1} /> : null}
          <circle cx={ox} cy={oy} r={OWN_RADIUS} className="fill-chart-1 stroke-foreground stroke-2" />
          <text x={label.x} y={label.y + LABEL_HEIGHT - 3} className="fill-foreground font-mono text-[12px] font-medium">
            {own.name}
          </text>
        </svg>
      </div>
      <figcaption className="max-w-[72ch] text-[13px] text-muted-foreground">
        Each dot is one of the {group}. The larger dot with the name is this file, the {ordinal(changed)} of them by commits and the {ordinal(sized)} by functions plus decision points.
      </figcaption>
    </figure>
  );
}
