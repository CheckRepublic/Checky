import { AppLink } from "@/components/AppLink";
import { ModelTag } from "@/components/ModelText";
import { LabelChip } from "@/components/ResultCard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { Candidate } from "@/lib/today";
import { cn } from "@/lib/utils";

interface RaiseCardProps {
  repo: string;
  /** The decision candidate of the facts, or undefined when no draft is open. */
  decision: Candidate | undefined;
  className?: string;
}

/**
 * The open decision draft, in a fixed place. The reader takes it to the team: the card only opens the
 * draft on the Decisions page and changes nothing.
 */
export function RaiseCard({ repo, decision, className }: RaiseCardProps) {
  const draft = decision?.entries[0];
  return (
    <section data-checky-target="raise" className={cn("flex min-w-0 flex-col items-start gap-3 rounded-lg bg-card px-5 py-4 shadow-card lg:self-start", className)}>
      <h2 className="pr-[70px]">
        <LabelChip>To raise with your team</LabelChip>
      </h2>
      {draft ? (
        <>
          <p className="text-[17px] leading-snug font-semibold [overflow-wrap:anywhere]">{draft.title}</p>
          <p className="flex flex-wrap items-center gap-1.5">
            <ModelTag note="draft from the changes" title="Checky wrote this draft with a model, from the changes. No human has confirmed it" />
            <Badge variant="neutral">not confirmed</Badge>
          </p>
          <Button asChild size="lg" className="mt-1 max-sm:w-full">
            <AppLink href={`/${repo}/adrs${draft.note ? `#adr-${draft.note}` : ""}`}>Open the draft</AppLink>
          </Button>
        </>
      ) : (
        <p className="text-muted-foreground">No open decision draft.</p>
      )}
    </section>
  );
}
