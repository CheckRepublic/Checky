import { stopReason } from "@/lib/pipeline";

/** Which limit stopped a run: the token budget of the thinker, or the USD limit of a provider, and where it is set. */
export function StopBadge({ error }: { error: string | null | undefined }) {
  const stop = stopReason(error);
  if (!stop) return null;
  return (
    <span className="inline-flex flex-wrap items-baseline gap-x-1.5 rounded-md bg-warning-bg px-1.5 py-0.5 text-xs font-medium text-warning">
      stopped by the {stop.limit}
      {stop.setting ? <span className="font-normal text-muted-foreground">set with {stop.setting}</span> : null}
    </span>
  );
}
