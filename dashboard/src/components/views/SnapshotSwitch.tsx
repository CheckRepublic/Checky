import { AppLink } from "@/components/AppLink";
import { segmentItemClass, segmentTrackClass } from "@/components/Segmented";
import { formatDate, shortCommit } from "@/lib/format";
import type { Snapshot } from "@/lib/types";
import { cn } from "@/lib/utils";

interface SnapshotSwitchProps {
  snapshots: readonly Snapshot[];
  /** Label of the snapshot the page shows. */
  current: string | undefined;
  /** Address of the same page for another snapshot. */
  hrefFor: (label: string) => string;
  /** Show "Snapshot" in front of the track. Default: shown. */
  showLabel?: boolean;
  className?: string;
}

/** Chooses the analysed state of the code, for example t0 or head. Hidden when there is only one. */
export function SnapshotSwitch({ snapshots, current, hrefFor, showLabel = true, className }: SnapshotSwitchProps) {
  if (snapshots.length < 2) return null;
  return (
    <nav className={cn("flex items-center gap-2", className)} aria-label="Snapshot">
      {showLabel ? <span className="text-[13px] whitespace-nowrap text-muted-foreground">Snapshot</span> : null}
      <div className={segmentTrackClass}>
        {snapshots.map((snapshot) => (
          <AppLink
            key={snapshot.frame || snapshot.label}
            href={hrefFor(snapshot.label)}
            scroll={false}
            className={cn(segmentItemClass, "group/snap")}
            aria-current={snapshot.label === current ? "true" : undefined}
            title={`Commit ${shortCommit(snapshot.commit)} of ${formatDate(snapshot.date)}`}
          >
            {snapshot.label}
            <span className="text-xs font-normal text-faint group-aria-[current=true]/snap:text-muted-foreground">{formatDate(snapshot.date)}</span>
          </AppLink>
        ))}
      </div>
    </nav>
  );
}
