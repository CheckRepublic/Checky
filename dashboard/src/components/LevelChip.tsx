import { Badge } from "@/components/ui/badge";
import { LEVEL_HINT, LEVEL_NAME } from "@/lib/levels";
import type { Level } from "@/lib/types";
import { cn } from "@/lib/utils";

interface LevelChipProps {
  level: Level;
  /** Also shows the name of the level, for example "E2 Signal". */
  withName?: boolean;
  className?: string;
}

const RUNGS: readonly { level: Level; height: string }[] = [
  { level: 0, height: "h-[3px]" },
  { level: 1, height: "h-[5px]" },
  { level: 2, height: "h-[7px]" },
  { level: 3, height: "h-[9px]" },
  { level: 4, height: "h-[11px]" },
];

/** Level of a note, E0 to E4. The bars fill up with the level of abstraction. */
export function LevelChip({ level, withName = false, className }: LevelChipProps) {
  return (
    <Badge
      variant="neutral"
      className={cn("gap-1.5 pr-2 pl-1.5 align-middle text-foreground tabular-nums", className)}
      title={`E${level} ${LEVEL_NAME[level]}: ${LEVEL_HINT[level]}`}
    >
      <span className="inline-flex h-[11px] items-end gap-px" aria-hidden="true">
        {RUNGS.map((rung) => (
          <i key={rung.level} className={cn("block w-[2px] rounded-[1px]", rung.height, rung.level <= level ? "bg-chart-1" : "bg-border-strong/40")} />
        ))}
      </span>
      <span>
        E{level}
        {withName ? ` ${LEVEL_NAME[level]}` : ""}
      </span>
    </Badge>
  );
}
