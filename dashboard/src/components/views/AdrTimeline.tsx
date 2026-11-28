import type { ReactNode } from "react";

import { Chip } from "@/components/Chip";
import { ModelText } from "@/components/ModelText";
import { NoteLink } from "@/components/NoteLink";
import { NoteRef } from "@/components/NoteRef";
import { ReviewForm } from "@/components/ReviewForm";
import { getManifest } from "@/lib/board";
import { loadDecisions, violationsByTarget, type Decision, type DecisionBounds, type DecisionLink } from "@/lib/decisions";
import { pullRequestUrl, sourceLabel, sourceTitle } from "@/lib/drift";
import { githubUrl, headSnapshot } from "@/lib/format";
import { RELATION_LABEL } from "@/lib/levels";
import { cn } from "@/lib/utils";

import { BlockEmpty } from "./blocks";
import { ToneBadge, type BadgeTone } from "./ToneBadge";

interface AdrTimelineProps {
  repo: string;
  /** Ids of adr notes. An unbounded timeline can show every decision. */
  notes?: readonly string[];
  bounds?: DecisionBounds;
  /** Show the form for a verdict on every derived decision. Only the decisions page does. */
  review?: boolean;
  /** Ids of decisions the page shows in another list. A relation to one of them is still named. */
  linkable?: readonly string[];
}

const SLOT = 168;
const STRIP = { top: 16, axis: 118, bottom: 50, pad: 76 };

/** Line style by relation between two decisions. Also used by the keys below the strip. */
const ARC: Record<DecisionLink["type"], string> = {
  supersedes: "stroke-[2.25]",
  patches: "[stroke-dasharray:7_4]",
  relates_to: "[stroke-dasharray:1.5_4.5] [stroke-linecap:round]",
};

const KEY_LINE: Record<DecisionLink["type"], string> = {
  supersedes: "border-t-2 border-solid",
  patches: "border-t-[1.5px] border-dashed",
  relates_to: "border-t-[1.5px] border-dotted",
};

// A documented decision is a solid navy mark. A derived one is hollow, dashed and amber: a model wrote it.
const MARKER: Record<Decision["origin"], string> = {
  documented: "fill-chart-1 stroke-muted",
  confirmed: "fill-chart-1 stroke-muted",
  derived: "fill-llm-bg stroke-llm-strong [stroke-dasharray:3_2.5]",
};

const DOT: Record<Decision["origin"], string> = {
  documented: "bg-chart-1",
  confirmed: "bg-chart-1",
  derived: "border-[1.5px] border-dashed border-llm-strong bg-llm-bg",
};

function Strip({ decisions, links }: { decisions: readonly Decision[]; links: readonly DecisionLink[] }) {
  const width = Math.max(560, STRIP.pad * 2 + (decisions.length - 1) * SLOT);
  const height = STRIP.axis + STRIP.bottom;
  const position = new Map(decisions.map((decision, index) => [decision.note.id, STRIP.pad + index * SLOT]));
  // Arcs that meet at one decision land next to each other, so each one can be followed.
  const ends = new Map<string, number>();
  const total = new Map<string, number>();
  for (const link of links) {
    for (const id of [link.from, link.to]) total.set(id, (total.get(id) ?? 0) + 1);
  }
  const land = (id: string, x: number) => {
    const used = ends.get(id) ?? 0;
    ends.set(id, used + 1);
    return x + (used - ((total.get(id) ?? 1) - 1) / 2) * 9;
  };
  const arcs = [...links]
    .sort((a, b) => Math.abs((position.get(a.from) ?? 0) - (position.get(a.to) ?? 0)) - Math.abs((position.get(b.from) ?? 0) - (position.get(b.to) ?? 0)))
    .map((link) => {
      const fromX = position.get(link.from);
      const toX = position.get(link.to);
      if (fromX === undefined || toX === undefined) return null;
      const from = land(link.from, fromX);
      const to = land(link.to, toX);
      const span = Math.abs(fromX - toX) / SLOT;
      const lift = Math.min(STRIP.axis - STRIP.top - 12, 24 + span * 22);
      const y = STRIP.axis - 11;
      const label = RELATION_LABEL[link.type].out;
      return {
        key: `${link.from}|${link.to}|${link.type}`,
        type: link.type,
        d: `M${from},${y} C${from},${y - lift * 1.3} ${to},${y - lift * 1.3} ${to},${y}`,
        labelX: (from + to) / 2,
        labelY: y - lift,
        label,
      };
    })
    .filter((arc) => arc !== null);

  return (
    <div className="flex flex-col gap-1 overflow-x-auto rounded-lg bg-muted px-3 pt-1.5 pb-3">
      <svg className="block flex-none" width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Decisions in the order of their date, with the relations between them">
        <defs>
          <marker id="adr-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="9" markerHeight="9" markerUnits="userSpaceOnUse" orient="auto">
            <path d="M0,0 L10,5 L0,10 z" className="fill-muted-foreground" />
          </marker>
        </defs>
        <line className="stroke-border-strong stroke-2" x1={12} x2={width - 12} y1={STRIP.axis} y2={STRIP.axis} />
        {arcs.map((arc) => (
          <g key={arc.key}>
            <path className={cn("fill-none stroke-muted-foreground stroke-[1.5]", ARC[arc.type])} d={arc.d} markerEnd="url(#adr-arrow)" />
            <rect className="fill-muted" x={arc.labelX - arc.label.length * 3.2 - 5} y={arc.labelY - 10} width={arc.label.length * 6.4 + 10} height={15} rx={3} />
            <text className="fill-muted-foreground font-mono text-[10.5px]" x={arc.labelX} y={arc.labelY + 1} textAnchor="middle">
              {arc.label}
            </text>
          </g>
        ))}
        {decisions.map((decision) => {
          const x = position.get(decision.note.id) ?? 0;
          return (
            <a key={decision.note.id} href={`#adr-${decision.note.id}`} className="group">
              <title>{`${decision.adrId}: ${decision.title}`}</title>
              <circle className={cn("stroke-2", MARKER[decision.origin])} cx={x} cy={STRIP.axis} r={7} />
              <text className="fill-foreground font-mono text-xs font-semibold group-hover:fill-primary" x={x} y={STRIP.axis + 24} textAnchor="middle">
                {decision.adrId}
              </text>
              <text className="fill-faint font-mono text-[10.5px] tabular-nums" x={x} y={STRIP.axis + 39} textAnchor="middle">
                {decision.date}
              </text>
            </a>
          );
        })}
      </svg>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
          <i className={cn("size-2.5 rounded-full", DOT.documented)} />
          documented
        </span>
        <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
          <i className={cn("size-2.5 rounded-full", DOT.derived)} />
          derived, not confirmed
        </span>
        {(Object.keys(ARC) as DecisionLink["type"][]).map((type) => (
          <span key={type} className="inline-flex items-center gap-1.5 whitespace-nowrap">
            <i className={cn("h-0 w-6 border-muted-foreground", KEY_LINE[type])} />
            {RELATION_LABEL[type].out}
          </span>
        ))}
      </div>
    </div>
  );
}

const STATUS_TONE: Partial<Record<string, BadgeTone>> = { accepted: "green", superseded: "muted", proposed: "muted" };

/** One labelled line under a decision: File, Written from, Relations, Violated by. */
function Line({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-1 gap-x-3 gap-y-0.5 sm:grid-cols-[96px_minmax(0,1fr)] sm:items-baseline">
      <span className="text-xs text-muted-foreground">{label}</span>
      {children}
    </div>
  );
}

const LIST = "m-0 flex list-none flex-col gap-1 p-0 [&>li]:flex [&>li]:flex-wrap [&>li]:items-baseline [&>li]:gap-x-2 [&>li]:gap-y-0.5";

/** The decisions of a repository on a time line: documented ones and derived ones, with their relations. */
export async function AdrTimeline({ repo, notes, bounds, review = false, linkable }: AdrTimelineProps) {
  const [{ decisions, links, hasNamedDecision, others }, violations, manifest] = await Promise.all([
    loadDecisions(repo, notes, bounds, linkable),
    bounds ? null : violationsByTarget(repo),
    getManifest(repo),
  ]);
  if (decisions.length === 0) {
    // "notes" given: the view names its decisions. An empty list, or named ones outside the view, match nothing.
    let message = "The export holds no decision.";
    if (notes) {
      message = notes.length === 0 || hasNamedDecision ? "No decision matches this view." : "None of the named decisions is in the export.";
    }
    return <BlockEmpty>{message}</BlockEmpty>;
  }
  const byId = new Map([...decisions, ...others].map((decision) => [decision.note.id, decision]));
  const head = headSnapshot(manifest);
  const commit = head?.commit;

  return (
    <div className="flex min-w-0 flex-col gap-6">
      {/* One decision alone has no order and no relation to draw. */}
      {decisions.length > 1 ? <Strip decisions={decisions} links={links} /> : null}
      {/* The rail is drawn by the list, so it runs behind every dot without a gap. */}
      <ol className="relative m-0 flex list-none flex-col gap-2 p-0 before:absolute before:top-2 before:bottom-2 before:left-[5px] before:w-px before:bg-border">
        {decisions.map((decision) => {
          const derived = decision.origin === "derived";
          const related = links.filter((link) => link.from === decision.note.id || link.to === decision.note.id);
          // a finding belongs to one snapshot: the entry shows what breaks the decision at the newest one
          const broken = (violations?.get(decision.note.id) ?? []).filter((violation) => !head || violation.frame === head.frame);
          const fileUrl = decision.path && !bounds?.asOf
            ? (decision.note.locator?.url ?? githubUrl(manifest?.github, { commit, path: decision.path }))
            : null;
          // a derived decision also says why: the reason a pull request or issue states, and the alternatives
          const fromHistory = decision.origin !== "documented";
          const rows: Array<[string, string, string]> = [
            ["Context", decision.context, "not stated"],
            ["Decision", decision.decision, "not stated"],
            ...(fromHistory && decision.kindReason ? ([["Why it is an architecture decision", decision.kindReason, ""]] as Array<[string, string, string]>) : []),
            ...(fromHistory ? ([["Reason", decision.reason, "no pull request or issue states one"]] as Array<[string, string, string]>) : []),
            ...(fromHistory && decision.alternatives ? ([["Alternatives", decision.alternatives, ""]] as Array<[string, string, string]>) : []),
            ["Consequences", decision.consequences, "not stated"],
          ];
          const text = (
            <dl className="m-0 grid grid-cols-1 gap-x-6 gap-y-3 lg:grid-cols-3">
              {rows.map(([label, value, missing]) => (
                <div key={label} className="flex min-w-0 flex-col gap-0.5">
                  <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
                  <dd className="m-0 text-[13.5px] leading-normal [overflow-wrap:anywhere]">{value || <span className="text-faint">{missing}</span>}</dd>
                </div>
              ))}
            </dl>
          );
          const hasFoot = Boolean(decision.path) || derived || decision.sources.length > 0 || related.length > 0 || broken.length > 0;
          return (
            <li key={decision.note.id} id={`adr-${decision.note.id}`} className="group/adr relative scroll-mt-24 pl-7">
              <span className={cn("absolute top-[15px] left-0 size-[11px] rounded-full ring-4 ring-card", DOT[decision.origin])} aria-hidden="true" />
              <div className="flex min-w-0 flex-col gap-3 rounded-lg px-3 py-2.5 transition-colors group-target/adr:bg-accent">
                <header className="flex min-w-0 flex-col gap-1">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                    <span className="font-mono tabular-nums">{decision.date}</span>
                    <span aria-hidden="true">·</span>
                    <span className="font-mono">{decision.adrId}</span>
                    <span aria-hidden="true">·</span>
                    <ToneBadge tone={STATUS_TONE[decision.status] ?? "muted"} className="text-xs">
                      {decision.status}
                    </ToneBadge>
                    {broken.length > 0 ? (
                      <ToneBadge tone="red" className="text-xs">
                        {broken.length} {broken.length === 1 ? "violation" : "violations"}
                      </ToneBadge>
                    ) : null}
                    {derived ? (
                      <Chip tone="llm" title="A reasoned guess written from the history. No human has confirmed it, so it cannot cause a rule violation.">
                        derived, not confirmed
                      </Chip>
                    ) : decision.origin === "confirmed" ? (
                      <span title="Derived from the history and accepted by a human">derived, confirmed</span>
                    ) : null}
                    {derived ? (
                      decision.tier === "reasoned" ? (
                        <span title="A pull request or issue states why the team decided this">reason stated</span>
                      ) : (
                        <span title="No pull request or issue states a reason. Someone who was there can add it.">guess, no stated reason</span>
                      )
                    ) : null}
                    {fromHistory && decision.kind ? (
                      <span title={decision.kindReason || "The criterion of an architecture decision this one meets"}>
                        {decision.kind}
                        {decision.kindUnsure ? ", unsure: no change of the module graph was measured" : ""}
                      </span>
                    ) : null}
                    {decision.removedAfter ? <span title="The newest snapshot no longer holds this file">removed after {decision.removedAfter}</span> : null}
                  </div>
                  <NoteLink repo={repo} id={decision.note.id} className="text-[15px] leading-snug font-semibold">
                    {decision.title}
                  </NoteLink>
                </header>

                {fromHistory ? (
                  <ModelText type="llm" model={decision.model} note={derived ? "reasoned guess written from the history" : "written from the history, confirmed by a human"} wide>
                    {text}
                  </ModelText>
                ) : (
                  text
                )}
                {decision.review ? (
                  <div className="flex flex-col gap-1.5 text-[13px]">
                    <Line label="Reviewed">
                      <span>
                        {decision.review.verdict === "corrected" ? "Confirmed with a correction" : "Confirmed"} by <b>{decision.review.reviewer}</b> on{" "}
                        {decision.review.at.slice(0, 10)}
                        {decision.review.comment ? `: ${decision.review.comment}` : "."}
                      </span>
                    </Line>
                    {decision.reviewerReason ? (
                      <Line label="Their reason">
                        <span>{decision.reviewerReason}</span>
                      </Line>
                    ) : null}
                    {decision.reviewerAlternatives ? (
                      <Line label="Alternatives">
                        <span>{decision.reviewerAlternatives}</span>
                      </Line>
                    ) : null}
                  </div>
                ) : null}

                {hasFoot ? (
                  <div className="flex flex-col gap-1.5 text-[13px]">
                    {decision.path ? (
                      <Line label="File">
                        {fileUrl ? (
                          <a href={fileUrl} target="_blank" rel="noreferrer" className="font-mono text-xs [overflow-wrap:anywhere]">
                            {decision.path}
                          </a>
                        ) : (
                          <span className="font-mono text-xs [overflow-wrap:anywhere]">{decision.path}</span>
                        )}
                      </Line>
                    ) : null}
                    {derived || decision.sources.length > 0 ? (
                      <Line label="Written from">
                        {decision.sources.length === 0 ? (
                          <span className="text-muted-foreground">no source in the export</span>
                        ) : (
                          <ul className={LIST}>
                            {decision.sources.map((source) => {
                              const pull = source.kind === "change" ? pullRequestUrl(manifest?.github, source) : null;
                              return (
                                <li key={source.id}>
                                  <NoteRef repo={repo} note={source} id={source.id} label={sourceLabel(source)} bare />
                                  <span className="text-muted-foreground">{sourceLabel(source) === sourceTitle(source) ? "" : sourceTitle(source)}</span>
                                  {pull ? (
                                    <a href={pull} target="_blank" rel="noreferrer" className="text-xs whitespace-nowrap">
                                      on GitHub
                                    </a>
                                  ) : null}
                                </li>
                              );
                            })}
                            {decision.missingSources > 0 ? <li className="text-muted-foreground">{decision.missingSources} more sources are not in the export</li> : null}
                          </ul>
                        )}
                      </Line>
                    ) : null}
                    {related.length > 0 ? (
                      <Line label="Relations">
                        <ul className={LIST}>
                          {related.map((link) => {
                            const outgoing = link.from === decision.note.id;
                            const other = byId.get(outgoing ? link.to : link.from);
                            if (!other) return null;
                            return (
                              <li key={`${link.from}|${link.to}|${link.type}`}>
                                <span className="text-xs text-muted-foreground">{RELATION_LABEL[link.type][outgoing ? "out" : "in"]}</span>
                                <NoteRef repo={repo} note={other.note} id={other.note.id} label={`${other.adrId}: ${other.title}`} bare />
                              </li>
                            );
                          })}
                        </ul>
                      </Line>
                    ) : null}
                    {broken.length > 0 ? (
                      <Line label="Violated by">
                        <ul className={LIST}>
                          {broken.map((violation) => {
                            const target = violation.ranked ?? violation.finding;
                            return (
                              <li key={violation.finding.id}>
                                <NoteRef repo={repo} note={target} id={target.id} label={violation.title} bare />
                              </li>
                            );
                          })}
                        </ul>
                      </Line>
                    ) : null}
                  </div>
                ) : null}
                {review && fromHistory ? <ReviewForm repo={repo} adrId={decision.adrId} reviewed={decision.origin === "confirmed"} /> : null}
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
