"use client";

import { TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useRef, useState, type MouseEvent } from "react";

import { cn } from "@/lib/utils";

/** One tile of the map, ready to draw. The numbers are already words: this file holds no data logic. */
export interface LandedTile {
  key: string;
  /** The tile of the smaller modules. It is drawn last, in the bottom right corner, and its name may wrap. */
  group: boolean;
  /** The text the tile has room for: name and count, the name alone, or none. */
  label: "full" | "name" | "none";
  /** The name as the tile shows it: one line, or two lines broken after the first hyphen. */
  lines: string[];
  /** The module, or "12 smaller modules". */
  name: string;
  /** The second line of the tile: "3 changes". */
  count: string;
  /** Place and size in percent of the map. */
  left: number;
  top: number;
  width: number;
  height: number;
  /** Background and text colour: white for no change, a navy tint for changes, grey for the smaller modules. */
  tint: string;
  /** A new rule break or a change of structure names the module: the tile gets a red frame. */
  warn: boolean;
  /** The tile is wide enough for the warning mark next to its text as well. */
  mark: boolean;
  /** Measured phrases for the line under the map: lines of code, merged changes. */
  numbers: string[];
  /** The news of the module as measured sentences. `warn` is false for news that is good, such as a removed dependency. */
  news: { text: string; warn: boolean }[];
  href: string;
  /** The text of the link in the line under the map. */
  open: string;
}

export interface LandedLayout {
  id: string;
  /** Height of the map and the widths of the box that show this layout. */
  box: string;
  tiles: LandedTile[];
}

const touchOnly = () => window.matchMedia("(hover: none)").matches;

/** The warning mark of a module that a new rule break or a change of structure names. */
function WarnMark() {
  return (
    <span className="shrink-0 rounded-full bg-card p-0.5 text-destructive">
      <TriangleAlert className="size-3" aria-hidden="true" />
    </span>
  );
}

/**
 * The tiles of the map and the line under it. Hover or keyboard focus shows the numbers of a module in the line.
 * A screen without hover has no such step, so the first tap on a tile shows its numbers and the second tap
 * (or the link in the line) opens it. A tile too small for text keeps its name for screen readers, and the
 * line shows it like any other.
 */
export function ChangeTreemapTiles({ layouts }: { layouts: readonly LandedLayout[] }) {
  const [shown, setShown] = useState<LandedTile | null>(null);
  const tapped = useRef<string | null>(null);

  const onClick = (event: MouseEvent, tile: LandedTile) => {
    if (!touchOnly() || tapped.current === tile.key) return;
    event.preventDefault();
    tapped.current = tile.key;
    setShown(tile);
  };

  return (
    <>
      <div className="@container">
        {layouts.map((layout) => (
          <div key={layout.id} className={cn("relative w-full", layout.box)}>
            {layout.tiles.map((tile) => (
              <div key={tile.key} className="absolute" style={{ left: `${tile.left}%`, top: `${tile.top}%`, width: `${tile.width}%`, height: `${tile.height}%` }}>
                <Link
                  href={tile.href}
                  aria-label={[`${tile.name}: ${tile.numbers.join(", ")}`, ...tile.news.map((item) => item.text.replace(/\.$/, ""))].join(". ")}
                  onClick={(event) => onClick(event, tile)}
                  onMouseEnter={() => setShown(tile)}
                  onFocus={() => setShown(tile)}
                  className={cn(
                    "absolute inset-px flex flex-col gap-0.5 overflow-hidden rounded-[3px] no-underline ring-inset -outline-offset-4 outline-current hover:outline-2 focus-visible:outline-2",
                    tile.label === "full" ? "px-2 py-1.5" : "px-1.5 py-1",
                    tile.tint,
                    tile.warn ? "ring-2 ring-destructive" : "ring-1 ring-foreground/10",
                    shown?.key === tile.key && "outline-2",
                  )}
                >
                  {tile.label === "none" ? null : (
                    <span className="flex min-w-0 items-start gap-1">
                      <span className={cn("flex min-w-0 flex-col font-semibold", tile.label === "full" ? "text-[13px] leading-4" : "text-[11px] leading-[14px]")}>
                        {tile.group ? (
                          // "34 smaller modules" may wrap between its words.
                          <span className="line-clamp-2">{tile.name}</span>
                        ) : (
                          tile.lines.map((line) => (
                            <span key={line} className="truncate">
                              {line}
                            </span>
                          ))
                        )}
                      </span>
                      {/* A tile with a count line carries the mark there, so the name keeps the full width. */}
                      {tile.mark && tile.label !== "full" ? <WarnMark /> : null}
                    </span>
                  )}
                  {tile.label === "full" ? (
                    <span className="flex min-w-0 items-center gap-1">
                      <span className="truncate text-xs leading-4 tabular-nums">{tile.count}</span>
                      {tile.mark ? <WarnMark /> : null}
                    </span>
                  ) : null}
                </Link>
              </div>
            ))}
          </div>
        ))}
      </div>

      <p className="min-h-10 text-[13px] text-muted-foreground [overflow-wrap:anywhere]">
        {shown ? (
          <>
            <span className="font-semibold text-foreground">{shown.name}</span>
            {shown.numbers.map((text) => ` · ${text}`).join("")}
            {shown.news.map((item) => (
              <span key={item.text} className={item.warn ? "text-destructive" : "text-foreground"}>
                {" · "}
                {item.text}
              </span>
            ))}
            {" · "}
            <Link href={shown.href}>{shown.open}</Link>
          </>
        ) : (
          "Hover or tap a module for its numbers."
        )}
      </p>
    </>
  );
}
