import { AppLink } from "@/components/AppLink";
import type { ModuleGraph } from "@/lib/graph";
import { moduleHref } from "@/lib/links";

import styles from "./MiniGraph.module.css";

interface MiniGraphProps {
  repo: string;
  graph: ModuleGraph;
  /** Modules to draw. Modules the graph does not know are drawn dashed. */
  modules: readonly string[];
  /** Edges to emphasise, as "src->dst" keys. */
  highlight: readonly string[];
  snapshot?: string;
}

const MAX_NODES = 12;
const WIDTH = 760;
const CHAR = 7.4;
const NODE_HEIGHT = 30;

interface Box {
  name: string;
  x: number;
  y: number;
  w: number;
  known: boolean;
  cycle: boolean;
}

/** Point where the line from the centre of a box towards (tx, ty) leaves the box. */
function leave(box: Box, tx: number, ty: number): [number, number] {
  const dx = tx - box.x;
  const dy = ty - box.y;
  if (dx === 0 && dy === 0) return [box.x, box.y];
  const halfW = box.w / 2 + 3;
  const halfH = NODE_HEIGHT / 2 + 3;
  const scale = Math.min(dx === 0 ? Number.POSITIVE_INFINITY : halfW / Math.abs(dx), dy === 0 ? Number.POSITIVE_INFINITY : halfH / Math.abs(dy));
  return [box.x + dx * scale, box.y + dy * scale];
}

const fixed = (value: number): string => value.toFixed(1);

/**
 * A small picture of a few modules and the edges between them, drawn on the server as SVG.
 * The positions follow from the sorted module names, so the picture is the same in every run.
 */
export function MiniGraph({ repo, graph, modules, highlight, snapshot }: MiniGraphProps) {
  // When there are more modules than fit, the ends of the named edges come first, in the order the finding lists them.
  const wanted = new Set(modules);
  const ends = highlight.flatMap((key) => key.split("->")).filter((name) => wanted.has(name));
  const names = [...new Set([...ends, ...modules])].slice(0, MAX_NODES).sort((a, b) => a.localeCompare(b));
  if (names.length === 0) return null;

  const count = names.length;
  const height = count <= 2 ? 150 : count <= 4 ? 250 : 350;
  const cx = WIDTH / 2;
  const cy = height / 2;
  const rx = count === 1 ? 0 : count === 2 ? 190 : WIDTH / 2 - 120;
  const ry = count <= 2 ? 0 : height / 2 - 40;
  const boxes: Box[] = names.map((name, index) => {
    // Two modules sit left and right. More modules sit on an ellipse, the first one at the top.
    const angle = count === 2 ? Math.PI + index * Math.PI : -Math.PI / 2 + (index * 2 * Math.PI) / count;
    const info = graph.byName.get(name);
    return {
      name,
      x: cx + rx * Math.cos(angle),
      y: cy + ry * Math.sin(angle),
      w: Math.max(64, name.length * CHAR + 26),
      known: info !== undefined,
      cycle: info !== undefined && info.cycle !== -1,
    };
  });
  const boxOf = new Map(boxes.map((box) => [box.name, box]));
  const hot = new Set(highlight);
  const edges = graph.edges
    .filter((edge) => boxOf.has(edge.src) && boxOf.has(edge.dst))
    .map((edge) => ({ edge, hot: hot.has(`${edge.src}->${edge.dst}`) }))
    .sort((a, b) => Number(a.hot) - Number(b.hot));

  const summary = `${count} modules, ${edges.length} edges between them, ${edges.filter((item) => item.hot).length} of them named by the finding`;

  return (
    <figure className={styles.figure}>
      <svg viewBox={`0 0 ${WIDTH} ${height}`} className={styles.svg} role="img" aria-label={summary}>
        {edges.map(({ edge, hot: isHot }) => {
          const a = boxOf.get(edge.src)!;
          const b = boxOf.get(edge.dst)!;
          const dx = b.x - a.x;
          const dy = b.y - a.y;
          const length = Math.hypot(dx, dy) || 1;
          // The control point lies to the left of the direction of travel, so the two directions of a pair do not overlap.
          const bend = Math.min(46, length * 0.22);
          const mx = (a.x + b.x) / 2 + (dy / length) * bend;
          const my = (a.y + b.y) / 2 - (dx / length) * bend;
          const [sx, sy] = leave(a, mx, my);
          const [ex, ey] = leave(b, mx, my);
          const angle = Math.atan2(ey - my, ex - mx);
          const size = isHot ? 9 : 7;
          const wing = (offset: number) => `${fixed(ex - size * Math.cos(angle + offset))},${fixed(ey - size * Math.sin(angle + offset))}`;
          const tone = isHot ? (edge.inCycle ? styles.hotCycle : styles.hot) : styles.plain;
          // Point of the curve at its middle, for the weight.
          const lx = 0.25 * sx + 0.5 * mx + 0.25 * ex + (dy / length) * 11;
          const ly = 0.25 * sy + 0.5 * my + 0.25 * ey - (dx / length) * 11;
          return (
            <g key={`${edge.src}->${edge.dst}`} className={tone}>
              <title>{`${edge.src} uses ${edge.dst}: ${edge.weight} references`}</title>
              <path d={`M${fixed(sx)},${fixed(sy)} Q${fixed(mx)},${fixed(my)} ${fixed(ex)},${fixed(ey)}`} className={styles.line} />
              <polygon points={`${fixed(ex)},${fixed(ey)} ${wing(0.42)} ${wing(-0.42)}`} className={styles.head} />
              {isHot ? (
                <text x={fixed(lx)} y={fixed(ly + 4)} className={styles.weight} textAnchor="middle">
                  {edge.weight}
                </text>
              ) : null}
            </g>
          );
        })}
        {boxes.map((box) => {
          const shape = (
            <g className={`${styles.node} ${box.cycle ? styles.cycle : ""} ${box.known ? "" : styles.unknown}`}>
              <rect x={fixed(box.x - box.w / 2)} y={fixed(box.y - NODE_HEIGHT / 2)} width={fixed(box.w)} height={NODE_HEIGHT} rx={6} />
              <text x={fixed(box.x)} y={fixed(box.y + 4)} textAnchor="middle">
                {box.name}
              </text>
            </g>
          );
          return box.known ? (
            <AppLink key={box.name} href={moduleHref(repo, box.name, snapshot)} aria-label={`Open the module ${box.name}`}>
              {shape}
            </AppLink>
          ) : (
            <g key={box.name}>
              <title>Not a module of this snapshot</title>
              {shape}
            </g>
          );
        })}
      </svg>
      <figcaption className={styles.caption}>
        <span>
          <i className={styles.keyHot} /> thick, with its number of references: an edge the finding names
        </span>
        <span>
          <i className={styles.keyCycle} /> red: inside a cycle
        </span>
        <span>
          <i className={styles.keyPlain} /> other edges between these modules
        </span>
        {modules.length > names.length ? <span>{modules.length - names.length} more modules are not drawn</span> : null}
      </figcaption>
    </figure>
  );
}
