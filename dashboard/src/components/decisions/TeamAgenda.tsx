import { CheckIcon, ChevronRightIcon } from "lucide-react";

import { AppLink } from "@/components/AppLink";
import { Panel } from "@/components/Panel";
import { Segmented } from "@/components/Segmented";
import { Button } from "@/components/ui/button";
import type { AgendaPoint } from "@/lib/agenda";

import { CopyAgenda } from "./CopyAgenda";

interface TeamAgendaProps {
  /** "Friday", "28 Oct", "February 2025". Empty when the export holds no period: the agenda then shows the newest drafts. */
  since: string;
  points: readonly AgendaPoint[];
  /** Points of the period that the agenda does not show, by type. */
  more: { new: number; against: number };
  /** The periods of the briefing, for the switch. Empty: no switch. */
  periods: readonly { label: string; href: string; active: boolean; title?: string }[];
  /** The heading of the copied text. */
  heading: string;
}

const TYPE: Record<AgendaPoint["type"], string> = { new: "New in the code", against: "Against an earlier decision" };

/**
 * The agenda for the team meeting (docs/adr/0329): the decisions found in the code inside the period and the drift
 * against an earlier decision, the most important first. Every point opens its own page with the evidence.
 */
export function TeamAgenda({ since, points, more, periods, heading }: TeamAgendaProps) {
  const rest = [more.new > 0 ? `${more.new} more new ${more.new === 1 ? "decision" : "decisions"} in the history below` : "", more.against > 0 ? `${more.against} more under “Drift against decisions”` : ""].filter(Boolean);
  return (
    <Panel
      id="agenda"
      data-checky-target="agenda"
      title="Agenda for the team meeting"
      description={since ? `Decisions found in the code since ${since}, and drift against earlier ones` : "The newest decisions found in the code, and drift against earlier ones"}
      info="I read these decisions out of the pull requests. Nobody wrote them down as a decision, so your team says whether each one was intended. The order: drift against a decision first, then the new decisions, the one that rests on the most sources first."
      actions={
        <div className="flex flex-wrap items-center gap-2">
          {periods.length > 1 ? <Segmented label="Period" showLabel={false} options={periods} /> : null}
          {points.length > 0 ? <CopyAgenda heading={heading} points={points} /> : null}
        </div>
      }
      flush
      className="scroll-mt-4"
    >
      {points.length === 0 ? (
        <p className="flex items-center gap-2.5 px-5 pb-4 text-muted-foreground">
          <CheckIcon className="size-4 shrink-0 text-success" aria-hidden="true" />
          {since ? `No new decision since ${since}, and nothing runs against an earlier one.` : "No new decision, and nothing runs against an earlier one."}
        </p>
      ) : (
        <ol className="m-0 flex list-none flex-col divide-y divide-border border-t border-border p-0">
          {points.map((point, index) => (
            <li key={point.id} className="grid min-w-0 grid-cols-[2rem_minmax(0,1fr)] gap-x-3 gap-y-2 px-5 py-3.5 lg:grid-cols-[2rem_minmax(0,1fr)_auto] lg:items-center">
              <span className="pt-0.5 text-lg leading-snug font-semibold text-muted-foreground tabular-nums lg:self-start" aria-hidden="true">
                {index + 1}
              </span>
              <div className="flex min-w-0 flex-col gap-1">
                <h3 className="text-[15px] leading-snug font-semibold [overflow-wrap:anywhere]">{point.title}</h3>
                <p className="text-[13px] leading-relaxed text-muted-foreground [overflow-wrap:anywhere]">{point.what}</p>
                {point.reason ? (
                  <p className="text-[13px] leading-relaxed [overflow-wrap:anywhere]">
                    <span className="text-muted-foreground">Reason stated: </span>
                    {point.reason}
                  </p>
                ) : null}
                <p className="text-xs text-muted-foreground">
                  <span className={point.type === "against" ? "font-semibold text-warning" : undefined}>{TYPE[point.type]}</span>
                  {point.meta ? ` · ${point.meta}` : ""}
                </p>
              </div>
              <Button asChild variant="outline" size="sm" className="col-start-2 justify-self-start lg:col-start-3">
                <AppLink href={point.href}>
                  Open the brief
                  <ChevronRightIcon data-icon="inline-end" aria-hidden="true" />
                </AppLink>
              </Button>
            </li>
          ))}
        </ol>
      )}
      {rest.length > 0 ? <p className="border-t border-border px-5 py-3 text-xs text-muted-foreground">{rest.join(" · ")}</p> : null}
    </Panel>
  );
}
