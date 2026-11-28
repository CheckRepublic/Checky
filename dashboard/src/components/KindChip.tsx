import { cn } from "@/lib/utils";

import { Chip } from "./Chip";

/** Kind of a note, for example "finding.ranked". */
export function KindChip({ kind, className }: { kind: string; className?: string }) {
  return (
    <Chip tone="neutral" mono title={`Kind: ${kind}`} className={cn("max-w-64", className)}>
      {kind}
    </Chip>
  );
}
