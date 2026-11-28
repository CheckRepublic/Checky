import { cn } from "@/lib/utils";

import { AppLink } from "./AppLink";

// The hairline keeps the track visible on the page background, which is the same grey as bg-muted in light mode.
export const segmentTrackClass = "inline-flex max-w-full flex-wrap items-center gap-0.5 rounded-full bg-muted p-0.5 shadow-[inset_0_0_0_1px_var(--border)]";

export const segmentItemClass =
  "inline-flex h-7 items-center gap-1.5 rounded-full px-3 text-[13px] font-medium whitespace-nowrap text-muted-foreground no-underline transition-colors hover:text-foreground aria-[current=true]:bg-card aria-[current=true]:text-foreground aria-[current=true]:shadow-[0_1px_3px_rgb(0_0_0/0.14)]";

interface SegmentedProps {
  /** What the switch chooses, for example "Pair". Also the accessible name of the group. */
  label: string;
  /** Show the label in front of the track. Default: shown. */
  showLabel?: boolean;
  options: readonly { label: string; href: string; active: boolean; title?: string }[];
  className?: string;
}

/** A row of links of which one is active, for example the pair of snapshots. The choice lives in the URL. */
export function Segmented({ label, showLabel = true, options, className }: SegmentedProps) {
  return (
    <nav className={cn("flex items-center gap-2", className)} aria-label={label}>
      {showLabel ? <span className="text-[13px] whitespace-nowrap text-muted-foreground">{label}</span> : null}
      <div className={segmentTrackClass}>
        {options.map((option) => (
          <AppLink
            key={option.href}
            href={option.href}
            scroll={false}
            className={segmentItemClass}
            aria-current={option.active ? "true" : undefined}
            title={option.title}
          >
            {option.label}
          </AppLink>
        ))}
      </div>
    </nav>
  );
}
