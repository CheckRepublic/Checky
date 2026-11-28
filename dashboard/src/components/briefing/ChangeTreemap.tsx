import { TriangleAlert } from "lucide-react";

import { formatInt } from "@/lib/format";
import { num, recList, str, strList } from "@/lib/payload";
import { PERSONA_PARAM } from "@/lib/persona";
import { withParams } from "@/lib/snapshots";
import { comparisonPhrase, type Facts } from "@/lib/today";
import { cn } from "@/lib/utils";

import { ChangeTreemapTiles, type LandedLayout, type LandedTile } from "./ChangeTreemapTiles";
import { typeName } from "./words";

/** One module of the field `landed` of the facts (src/checky/kinds/stage5.py). */
interface Landed {
  module: string;
  /** Lines of code at the newest snapshot. */
  loc: number;
  /** Merged changes of the comparison that touched the module. */
  changes: number;
  /** Candidate types of the facts that name the module: rule-break, structure. */
  news: string[];
}

/** One tile before it has a place: one module, or the smaller modules together. */
type Cell = Landed[];

interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

// A tile must hold a module name and "12 changes" in two lines. Sizes in px of the layout it is computed for.
const MIN_WIDTH = 84;
const MIN_HEIGHT = 46;
// The tile of the smaller modules holds "12 smaller modules" in one line.
const REST_MIN_WIDTH = 140;
// More tiles than this are hard to scan, however large the screen is.
const MOST_TILES = 24;
// Modules with changes that the line under the map names for the tile of the smaller modules.
const NAMED_IN_REST = 5;

// The map is computed once per width of its box, because a treemap for a wide box is unreadable in a narrow
// one. The box shows the one that fits (container queries). The height is fixed and the width follows the
// page, so a tile is never much narrower than computed.
const LAYOUTS = [
  { id: "narrow", box: "h-[400px] @min-[30rem]:hidden", width: 300, height: 400 },
  { id: "medium", box: "h-[380px] @max-[30rem]:hidden @min-[45rem]:hidden", width: 520, height: 380 },
  { id: "wide", box: "h-[400px] @max-[45rem]:hidden", width: 800, height: 400 },
] as const;

// White for no change, then four navy tints. The strongest tint takes the card colour as text colour.
const TINT = ["bg-card text-foreground", "bg-chart-1/10 text-foreground", "bg-chart-1/25 text-foreground", "bg-chart-1/45 text-foreground", "bg-chart-1/85 text-card"] as const;
// The tile of the smaller modules has no tint: it stands for several counts.
const REST_TINT = "bg-muted text-foreground";

const sum = (values: readonly number[]) => values.reduce((total, value) => total + value, 0);
const plural = (count: number, word: string) => `${formatInt(count)} ${word}${count === 1 ? "" : "s"}`;
const locOf = (cell: Cell) => sum(cell.map((entry) => entry.loc));

/**
 * Squarified treemap (Bruls, Huizing, van Wijk): a row along the shorter side takes one more value as long as
 * the worst aspect ratio in the row does not get worse. `values` are sorted, largest first, and one box per
 * value comes back in the same order.
 */
function squarify(values: readonly number[], width: number, height: number): Box[] {
  const scale = (width * height) / sum(values);
  const boxes: Box[] = [];
  let x = 0;
  let y = 0;
  let w = width;
  let h = height;
  let row: number[] = [];

  const worst = (areas: readonly number[], side: number) => {
    const total = sum(areas);
    return Math.max((side * side * Math.max(...areas)) / (total * total), (total * total) / (side * side * Math.min(...areas)));
  };
  const place = () => {
    const total = sum(row);
    if (w >= h) {
      const column = total / h;
      let top = y;
      for (const area of row) {
        boxes.push({ x, y: top, w: column, h: area / column });
        top += area / column;
      }
      x += column;
      w -= column;
    } else {
      const band = total / w;
      let left = x;
      for (const area of row) {
        boxes.push({ x: left, y, w: area / band, h: band });
        left += area / band;
      }
      y += band;
      h -= band;
    }
    row = [];
  };

  for (const value of values) {
    const area = value * scale;
    if (row.length > 0 && worst([...row, area], Math.min(w, h)) > worst(row, Math.min(w, h))) place();
    row.push(area);
  }
  if (row.length > 0) place();
  return boxes;
}

/**
 * The tiles of one layout: as many of the largest modules as stay readable, each with its own tile, and
 * the smaller modules together in one tile.
 */
function placed(modules: readonly Landed[], width: number, height: number): { cell: Cell; box: Box }[] {
  let tiles: { cell: Cell; box: Box }[] = [];
  for (let single = Math.min(modules.length, MOST_TILES); single >= 1; single -= 1) {
    const rest = modules.slice(single);
    // One module left over is its own tile, which the step before has tried.
    if (rest.length === 1) continue;
    const cells: Cell[] = modules.slice(0, single).map((entry) => [entry]);
    if (rest.length > 0) cells.push(rest);
    cells.sort((a, b) => locOf(b) - locOf(a) || a.length - b.length || a[0]!.module.localeCompare(b[0]!.module));
    const boxes = squarify(cells.map(locOf), width, height);
    tiles = cells.map((cell, index) => ({ cell, box: boxes[index]! }));
    if (tiles.every(({ cell, box }) => box.w >= (cell.length > 1 ? REST_MIN_WIDTH : MIN_WIDTH) && box.h >= MIN_HEIGHT)) break;
  }
  return tiles;
}

/** "since Thursday", "in the last 30 days", "since Feb 2025": the comparison at the end of a sentence. */
function sinceWords(facts: Facts): string {
  const phrase = comparisonPhrase(facts);
  return phrase.startsWith("since ") ? phrase : `in ${phrase}`;
}

interface ChangeTreemapProps {
  repo: string;
  /** The facts of the chosen comparison. The map reads their field `landed`. */
  facts: Facts;
  className?: string;
}

/**
 * "Where the changes landed": every module as a tile. The size is its lines of code, the tint is the number
 * of merged changes of the chosen comparison that touched it, and a red frame marks a module that a new
 * rule break or a change of structure names. A tile opens the Engineer page with that module chosen.
 */
export function ChangeTreemap({ repo, facts, className }: ChangeTreemapProps) {
  const modules: Landed[] = recList(facts.note.payload.landed)
    .map((entry) => ({ module: str(entry.module), loc: num(entry.loc) ?? 0, changes: num(entry.changes) ?? 0, news: strList(entry.news) }))
    .filter((entry) => entry.module.length > 0)
    .sort((a, b) => b.loc - a.loc || a.module.localeCompare(b.module));
  const since = sinceWords(facts);
  const frame = cn("flex min-w-0 flex-col gap-3 rounded-lg bg-card px-5 py-4 shadow-card", className);
  const title = <h2 className="text-base leading-snug font-semibold">Where the changes landed</h2>;

  // Facts written before the field existed. The tile keeps its place, so the page does not shift.
  if (sum(modules.map((entry) => entry.loc)) <= 0) {
    return (
      <section data-checky-target="landed" className={frame}>
        {title}
        <p className="text-muted-foreground">These facts hold no module sizes.</p>
      </section>
    );
  }

  const most = Math.max(...modules.map((entry) => entry.changes));
  // Four steps on a square-root scale: most modules see few changes, and those must still differ.
  // Step s ends at most * (s / 4)^2, so the legend and the tiles use the same whole numbers.
  const upper = (step: number) => Math.floor((most * step * step) / 16);
  const stepOf = (changes: number) => (changes <= 0 ? 0 : ([1, 2, 3].find((step) => changes <= upper(step)) ?? 4));
  const legend = [1, 2, 3, 4].flatMap((step) => {
    const from = upper(step - 1) + 1;
    const to = upper(step);
    return from > to ? [] : [{ step, text: from === to ? formatInt(from) : `${formatInt(from)} to ${formatInt(to)}` }];
  });

  // The news of a module in words: the measured titles of the candidates that name it. A rule break that
  // is gone, or a dependency that was removed, is news but no warning.
  const newsOf = (entry: Landed): LandedTile["news"] => {
    const named = facts.candidates.filter((candidate) => entry.news.includes(candidate.type) && candidate.modules.includes(entry.module));
    if (named.length === 0) return entry.news.map((type) => ({ text: typeName(type), warn: true }));
    return named.map((candidate) => ({ text: candidate.title, warn: candidate.direction !== "better" }));
  };
  const engineer = (module?: string) => withParams(`/${repo}`, { [PERSONA_PARAM]: "engineer", since: facts.compare, module });

  const tile = (cell: Cell, box: Box, width: number, height: number): LandedTile => {
    const place = { left: (box.x / width) * 100, top: (box.y / height) * 100, width: (box.w / width) * 100, height: (box.h / height) * 100 };
    const first = cell[0]!;
    if (cell.length === 1) {
      return {
        ...place,
        key: first.module,
        name: first.module,
        count: plural(first.changes, "change"),
        tint: TINT[stepOf(first.changes)]!,
        warn: newsOf(first).some((item) => item.warn),
        numbers: [`${formatInt(first.loc)} lines of code`, `${plural(first.changes, "merged change")} ${since}`],
        news: newsOf(first),
        href: engineer(first.module),
        open: `Open ${first.module} as Engineer`,
      };
    }
    // The smaller modules together. One change can touch several of them, so their counts are not added:
    // the tile says how many of the modules changed.
    const changed = cell.filter((entry) => entry.changes > 0).sort((a, b) => b.changes - a.changes || a.module.localeCompare(b.module));
    // One sentence per piece of news, with the modules of the tile it names in front.
    const news = new Map<string, { names: string[]; warn: boolean }>();
    for (const entry of cell) for (const item of newsOf(entry)) news.set(item.text, { names: [...(news.get(item.text)?.names ?? []), entry.module], warn: item.warn });
    const namedChanged = changed.slice(0, NAMED_IN_REST).map((entry) => `${entry.module} (${formatInt(entry.changes)})`);
    if (changed.length > NAMED_IN_REST) namedChanged.push(`${formatInt(changed.length - NAMED_IN_REST)} more`);
    return {
      ...place,
      key: `rest:${cell.length}`,
      name: `${formatInt(cell.length)} smaller modules`,
      count: `${formatInt(changed.length)} with changes`,
      tint: REST_TINT,
      warn: [...news.values()].some((item) => item.warn),
      numbers: [
        `${formatInt(locOf(cell))} lines of code together`,
        changed.length > 0 ? `${formatInt(changed.length)} of them with merged changes ${since}: ${namedChanged.join(", ")}` : `no merged changes ${since}`,
      ],
      news: [...news].map(([text, item]) => ({ text: `${item.names.join(", ")}: ${text}`, warn: item.warn })),
      href: engineer(),
      open: "Open the Engineer page",
    };
  };

  const layouts: LandedLayout[] = LAYOUTS.map((layout) => ({
    id: layout.id,
    box: layout.box,
    tiles: placed(modules, layout.width, layout.height).map(({ cell, box }) => tile(cell, box, layout.width, layout.height)),
  }));
  const swatch = "inline-block size-3 shrink-0 rounded-[3px] ring-inset";

  return (
    <section data-checky-target="landed" className={frame}>
      <header className="flex min-w-0 flex-col gap-0.5">
        {title}
        <p className="text-sm text-muted-foreground">
          {plural(modules.length, "module")}. Size is lines of code, colour is merged changes {since}.
        </p>
      </header>

      <ul className="m-0 flex list-none flex-wrap items-center gap-x-3 gap-y-1 p-0 text-xs text-muted-foreground" aria-label="Legend">
        <li>Merged changes:</li>
        <li className="flex items-center gap-1.5 tabular-nums">
          <span className={cn(swatch, "ring-1 ring-foreground/10", TINT[0])} aria-hidden="true" />0
        </li>
        {legend.map((entry) => (
          <li key={entry.step} className="flex items-center gap-1.5 tabular-nums">
            <span className={cn(swatch, "ring-1 ring-foreground/10", TINT[entry.step])} aria-hidden="true" />
            {entry.text}
          </li>
        ))}
        <li className="flex items-center gap-1.5">
          <span className={cn(swatch, "ring-2 ring-destructive")} aria-hidden="true" />
          <TriangleAlert className="size-3 text-destructive" aria-hidden="true" />
          New rule break or change of structure
        </li>
      </ul>

      <ChangeTreemapTiles layouts={layouts} />
    </section>
  );
}
