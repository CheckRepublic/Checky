import { Chip } from "@/components/Chip";
import { KindChip } from "@/components/KindChip";
import { LevelChip } from "@/components/LevelChip";
import { NoteLink } from "@/components/NoteLink";
import type { Finding } from "@/lib/findings";
import type { Note } from "@/lib/types";

import styles from "./JudgmentView.module.css";
import { ModelBlock } from "./ModelBlock";

const text = (value: unknown): string => (typeof value === "string" ? value : "");

const VERDICT_TEXT: Record<string, string> = {
  confirmed: "confirmed",
  disputed: "disputed",
  needs_context: "needs context",
};

interface JudgmentViewProps {
  repo: string;
  finding: Finding;
  /** Also lists the evidence the model cited, with its quotes. */
  detail?: boolean;
  /** Notes by id, to show the summary of a cited note. */
  notes?: ReadonlyMap<string, Note>;
}

/**
 * What the model says about a finding: claim (interpretation), impact and action (proposal).
 * Always drawn as model output. A finding without a judgment is a normal state and is said plainly.
 */
export function JudgmentView({ repo, finding, detail = false, notes }: JudgmentViewProps) {
  const judgment = finding.judgment;

  if (!judgment) {
    const rejected = finding.rejectedJudgment;
    return (
      <div className={styles.none}>
        <span className={styles.noneTitle}>{rejected ? "Judgment rejected" : "No judgment"}</span>
        <p>
          {rejected
            ? "The model wrote a judgment, and the write gate refused it. The finding stays with its measurements."
            : finding.notAnalysed
              ? "Nothing was analysed here, so there is nothing a model could judge."
              : "No model judged this finding. The measurements stand on their own."}
        </p>
        {rejected ? <NoteLink repo={repo} id={rejected.id} /> : null}
      </div>
    );
  }

  const payload = judgment.payload;
  const verdict = text(payload.verdict);
  const confidence = text(payload.confidence);
  const evidence = (Array.isArray(payload.evidence) ? payload.evidence : []).filter(
    (item): item is Record<string, unknown> => typeof item === "object" && item !== null,
  );
  const parts: { label: string; tag: string; value: string }[] = [
    { label: "Claim", tag: "interpretation", value: text(payload.claim) },
    { label: "Impact", tag: "interpretation", value: text(payload.impact) },
    { label: "Action", tag: "proposal", value: text(payload.action) },
  ].filter((part) => part.value.length > 0);

  return (
    <ModelBlock
      source="llm"
      label="Interpretation and proposal"
      model={text(payload.model) || null}
      aside={
        <>
          {verdict ? <Chip tone={verdict === "disputed" ? "out" : "llm"}>verdict: {VERDICT_TEXT[verdict] ?? verdict}</Chip> : null}
          {confidence ? <Chip tone="llm">confidence: {confidence}</Chip> : null}
        </>
      }
    >
      {parts.length === 0 ? (
        <NoteLink repo={repo} id={judgment.id}>
          {judgment.summary}
        </NoteLink>
      ) : (
        <dl className={styles.parts}>
          {parts.map((part) => (
            <div key={part.label} className={styles.part}>
              <dt>
                {part.label}
                <span className={styles.tag}>{part.tag}</span>
              </dt>
              <dd>{part.value}</dd>
            </div>
          ))}
        </dl>
      )}

      {verdict === "disputed" ? (
        <p className={styles.remark}>The model disputes the finding. The rank stays: no model takes part in the order.</p>
      ) : null}
      {verdict === "needs_context" ? <p className={styles.remark}>The model could not decide from the evidence it was given.</p> : null}

      {detail ? (
        <div className={styles.evidence}>
          <span className={styles.evidenceTitle}>Cited evidence</span>
          {evidence.length === 0 ? (
            <p className={styles.remark}>The judgment cites no note.</p>
          ) : (
            <ul className={styles.cites}>
              {evidence.map((item, index) => {
                const id = text(item.note);
                const cited = notes?.get(id);
                const quote = text(item.quote);
                return (
                  <li key={`${id}:${index}`} className={styles.cite}>
                    <span className="row">
                      {cited ? (
                        <>
                          <LevelChip level={cited.level} />
                          <KindChip kind={cited.kind} />
                        </>
                      ) : null}
                      {id ? (
                        <NoteLink repo={repo} id={id}>
                          {cited?.summary || id}
                        </NoteLink>
                      ) : (
                        <span className="faint">no note id</span>
                      )}
                    </span>
                    {quote ? (
                      <blockquote className={styles.quote} title="Quote from the cited note, checked word for word by the write gate">
                        {quote}
                      </blockquote>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      ) : null}

      <div className={styles.foot}>
        <NoteLink repo={repo} id={judgment.id} className={styles.link}>
          Open the judgment note
        </NoteLink>
      </div>
    </ModelBlock>
  );
}
