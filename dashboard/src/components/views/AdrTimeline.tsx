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

import styles from "./AdrTimeline.module.css";
import shared from "./views.module.css";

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
    <div className={styles.stripScroll}>
      <svg className={styles.strip} width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Decisions in the order of their date, with the relations between them">
        <defs>
          <marker id="adr-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="9" markerHeight="9" markerUnits="userSpaceOnUse" orient="auto">
            <path d="M0,0 L10,5 L0,10 z" className={styles.arrowHead} />
          </marker>
        </defs>
        <line className={styles.axis} x1={12} x2={width - 12} y1={STRIP.axis} y2={STRIP.axis} />
        {arcs.map((arc) => (
          <g key={arc.key}>
            <path className={`${styles.arc} ${styles[arc.type]}`} d={arc.d} markerEnd="url(#adr-arrow)" />
            <rect className={styles.arcBack} x={arc.labelX - arc.label.length * 3.2 - 5} y={arc.labelY - 10} width={arc.label.length * 6.4 + 10} height={15} rx={3} />
            <text className={styles.arcLabel} x={arc.labelX} y={arc.labelY + 1} textAnchor="middle">
              {arc.label}
            </text>
          </g>
        ))}
        {decisions.map((decision) => {
          const x = position.get(decision.note.id) ?? 0;
          return (
            <a key={decision.note.id} href={`#adr-${decision.note.id}`} className={styles.stop}>
              <title>{`${decision.adrId}: ${decision.title}`}</title>
              <circle className={`${styles.marker} ${styles[decision.origin]}`} cx={x} cy={STRIP.axis} r={7} />
              <text className={styles.stopId} x={x} y={STRIP.axis + 24} textAnchor="middle">
                {decision.adrId}
              </text>
              <text className={styles.stopDate} x={x} y={STRIP.axis + 39} textAnchor="middle">
                {decision.date}
              </text>
            </a>
          );
        })}
      </svg>
      <div className={styles.keys}>
        <span>
          <i className={`${styles.keyDot} ${styles.documented}`} />
          documented in the repository
        </span>
        <span>
          <i className={`${styles.keyDot} ${styles.derived}`} />
          derived from history, not confirmed
        </span>
        <span>
          <i className={`${styles.keyLine} ${styles.supersedes}`} />
          supersedes
        </span>
        <span>
          <i className={`${styles.keyLine} ${styles.patches}`} />
          patches
        </span>
        <span>
          <i className={`${styles.keyLine} ${styles.relates_to}`} />
          relates to
        </span>
      </div>
    </div>
  );
}

const STATUS_TONE = { accepted: "core", superseded: "neutral", proposed: "neutral" } as const;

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
    return <p className={shared.emptyBlock}>{message}</p>;
  }
  const byId = new Map([...decisions, ...others].map((decision) => [decision.note.id, decision]));
  const head = headSnapshot(manifest);
  const commit = head?.commit;

  return (
    <div className={styles.timeline}>
      {/* One decision alone has no order and no relation to draw. */}
      {decisions.length > 1 ? <Strip decisions={decisions} links={links} /> : null}
      <ol className={styles.cards}>
        {decisions.map((decision) => {
          const derived = decision.origin === "derived";
          const related = links.filter((link) => link.from === decision.note.id || link.to === decision.note.id);
          // a finding belongs to one snapshot: the card shows what breaks the decision at the newest one
          const broken = (violations?.get(decision.note.id) ?? []).filter((violation) => !head || violation.frame === head.frame);
          const fileUrl = decision.path && !bounds?.asOf
            ? (decision.note.locator?.url ?? githubUrl(manifest?.github, { commit, path: decision.path }))
            : null;
          const text = (
            <dl className={styles.text}>
              <div>
                <dt>Context</dt>
                <dd>{decision.context || <span className="faint">not stated</span>}</dd>
              </div>
              <div>
                <dt>Decision</dt>
                <dd>{decision.decision || <span className="faint">not stated</span>}</dd>
              </div>
              {decision.origin !== "documented" ? (
                <>
                  <div>
                    <dt>Reason</dt>
                    <dd>{decision.reason || <span className="faint">no pull request or issue states one</span>}</dd>
                  </div>
                  {decision.alternatives ? (
                    <div>
                      <dt>Alternatives</dt>
                      <dd>{decision.alternatives}</dd>
                    </div>
                  ) : null}
                </>
              ) : null}
              <div>
                <dt>Consequences</dt>
                <dd>{decision.consequences || <span className="faint">not stated</span>}</dd>
              </div>
            </dl>
          );
          return (
            <li key={decision.note.id} id={`adr-${decision.note.id}`} className={`${styles.card} ${styles[`card_${decision.origin}`]}`}>
              <header className={styles.head}>
                <span className={styles.date}>{decision.date}</span>
                <span className={styles.adrId}>{decision.adrId}</span>
                <NoteLink repo={repo} id={decision.note.id} className={styles.title}>
                  {decision.title}
                </NoteLink>
                <span className={styles.chips}>
                  {derived ? (
                    <Chip tone="llm" title="A reasoned guess written from the history. No human has confirmed it, so it cannot cause a rule violation.">
                      derived, not confirmed
                    </Chip>
                  ) : decision.origin === "confirmed" ? (
                    <Chip tone="core" title="Derived from the history and accepted by a human">
                      derived, confirmed
                    </Chip>
                  ) : (
                    <Chip title="A file in the repository states this decision">documented</Chip>
                  )}
                  <Chip tone={STATUS_TONE[decision.status as keyof typeof STATUS_TONE] ?? "neutral"}>{decision.status}</Chip>
                  {derived ? (
                    decision.tier === "reasoned" ? (
                      <Chip title="A pull request or issue states why the team decided this">reason stated</Chip>
                    ) : (
                      <Chip title="No pull request or issue states a reason. Someone who was there can add it.">guess, no stated reason</Chip>
                    )
                  ) : null}
                  {decision.removedAfter ? (
                    <Chip title="The newest snapshot no longer holds this file">removed after {decision.removedAfter}</Chip>
                  ) : null}
                  {broken.length > 0 ? (
                    <Chip tone="out">
                      {broken.length} {broken.length === 1 ? "violation" : "violations"}
                    </Chip>
                  ) : null}
                </span>
              </header>

              {decision.origin !== "documented" ? (
                <ModelText type="llm" model={decision.model} note={derived ? "reasoned guess written from the history" : "written from the history, confirmed by a human"} wide>
                  {text}
                </ModelText>
              ) : (
                text
              )}
              {decision.review ? (
                <dl className={styles.text}>
                  <div>
                    <dt>Reviewed</dt>
                    <dd>
                      {decision.review.verdict === "corrected" ? "Confirmed with a correction" : "Confirmed"} by <b>{decision.review.reviewer}</b> on{" "}
                      {decision.review.at.slice(0, 10)}
                      {decision.review.comment ? `: ${decision.review.comment}` : "."}
                    </dd>
                  </div>
                  {decision.reviewerReason ? (
                    <div>
                      <dt>Reason, as the reviewer states it</dt>
                      <dd>{decision.reviewerReason}</dd>
                    </div>
                  ) : null}
                  {decision.reviewerAlternatives ? (
                    <div>
                      <dt>Alternatives, as the reviewer states them</dt>
                      <dd>{decision.reviewerAlternatives}</dd>
                    </div>
                  ) : null}
                </dl>
              ) : null}

              <footer className={styles.foot}>
                {decision.path ? (
                  <div className={styles.line}>
                    <span className={styles.label}>File</span>
                    {fileUrl ? (
                      <a href={fileUrl} target="_blank" rel="noreferrer" className="mono">
                        {decision.path}
                      </a>
                    ) : (
                      <span className="mono">{decision.path}</span>
                    )}
                  </div>
                ) : null}
                {derived || decision.sources.length > 0 ? (
                  <div className={styles.line}>
                    <span className={styles.label}>Written from</span>
                    {decision.sources.length === 0 ? (
                      <span className="muted">no source in the export</span>
                    ) : (
                      <ul className={styles.sources}>
                        {decision.sources.map((source) => {
                          const pull = source.kind === "change" ? pullRequestUrl(manifest?.github, source) : null;
                          return (
                            <li key={source.id}>
                              <NoteRef repo={repo} note={source} id={source.id} label={sourceLabel(source)} bare />
                              <span className={styles.sourceTitle}>{sourceLabel(source) === sourceTitle(source) ? "" : sourceTitle(source)}</span>
                              {pull ? (
                                <a href={pull} target="_blank" rel="noreferrer" className={styles.external}>
                                  on GitHub
                                </a>
                              ) : null}
                            </li>
                          );
                        })}
                        {decision.missingSources > 0 ? <li className="muted">{decision.missingSources} more sources are not in the export</li> : null}
                      </ul>
                    )}
                  </div>
                ) : null}
                {related.length > 0 ? (
                  <div className={styles.line}>
                    <span className={styles.label}>Relations</span>
                    <ul className={styles.sources}>
                      {related.map((link) => {
                        const outgoing = link.from === decision.note.id;
                        const other = byId.get(outgoing ? link.to : link.from);
                        if (!other) return null;
                        return (
                          <li key={`${link.from}|${link.to}|${link.type}`}>
                            <span className={styles.relation}>{RELATION_LABEL[link.type][outgoing ? "out" : "in"]}</span>
                            <NoteRef repo={repo} note={other.note} id={other.note.id} label={`${other.adrId}: ${other.title}`} bare />
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                ) : null}
                {broken.length > 0 ? (
                  <div className={styles.line}>
                    <span className={styles.label}>Violated by</span>
                    <ul className={styles.sources}>
                      {broken.map((violation) => {
                        const target = violation.ranked ?? violation.finding;
                        return (
                          <li key={violation.finding.id}>
                            <NoteRef repo={repo} note={target} id={target.id} label={violation.title} bare />
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                ) : null}
              {review && decision.origin !== "documented" ? <ReviewForm repo={repo} adrId={decision.adrId} reviewed={decision.origin === "confirmed"} /> : null}
              </footer>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
