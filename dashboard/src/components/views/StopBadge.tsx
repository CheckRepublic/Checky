import { Chip } from "@/components/Chip";
import { stopReason } from "@/lib/pipeline";

/** Which limit stopped a run: the token budget of the thinker, or the USD limit of a provider, and where it is set. */
export function StopBadge({ error }: { error: string | null | undefined }) {
  const stop = stopReason(error);
  if (!stop) return null;
  return (
    // The setting can be long, so the chip wraps in a narrow row instead of cutting it off.
    <Chip tone="warning" className="h-auto min-h-[22px] flex-wrap gap-x-1.5 py-0.5 whitespace-normal">
      stopped by the {stop.limit}
      {stop.setting ? <span className="font-normal text-muted-foreground">set with {stop.setting}</span> : null}
    </Chip>
  );
}
