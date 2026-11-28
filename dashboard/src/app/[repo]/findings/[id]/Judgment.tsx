import { Chip, type ChipTone } from "@/components/Chip";
import { Fold } from "@/components/Fold";
import { NoteLink } from "@/components/NoteLink";
import { ModelBlock } from "@/components/views/ModelBlock";
import type { Finding } from "@/lib/findings";
import type { Note } from "@/lib/types";
import { CodeSpans } from "@/components/CodeSpans";

const text = (value: unknown): string => (typeof value === "string" ? value : "");

const VERDICT: Record<string, { label: string; tone: ChipTone }> = {
  confirmed: { label: "Confirmed", tone: "neutral" },
  disputed: { label: "Disputed", tone: "danger" },
  needs_context: { label: "Needs context", tone: "warning" },
};

/** The claim, impact and action of the judgment, or nothing when the model wrote none. */
export function judgmentParts(finding: Finding): { label: string; kind: string; value: string }[] {
  const payload = finding.judgment?.payload ?? {};
  return [
    { label: "Claim", kind: "interpretation", value: text(payload.claim) },
    { label: "Impact", kind: "interpretation", value: text(payload.impact) },
    { label: "Action", kind: "proposal", value: text(payload.action) },
  ].filter((part) => part.value.length > 0);
}

export function verdictChip(finding: Finding) {
  const verdict = text(finding.judgment?.payload.verdict);
  if (!verdict) return null;
  const entry = VERDICT[verdict] ?? { label: verdict, tone: "neutral" as const };
  return <Chip tone={entry.tone}>{entry.label}</Chip>;
}

/**
 * What the model says about a finding, in full: claim, impact and action as plain paragraphs,
 * then the evidence it cited. Drawn here instead of with JudgmentView so the page controls its layout.
 */
export function Judgment({ repo, finding, notes }: { repo: string; finding: Finding; notes: ReadonlyMap<string, Note> }) {
  const judgment = finding.judgment;
  if (!judgment) {
    const rejected = finding.rejectedJudgment;
    return (
      <div className="flex flex-col gap-1 rounded-lg bg-muted px-4 py-3">
        <span className="font-semibold">{rejected ? "Judgment rejected" : "No judgment"}</span>
        <p className="text-[13px] text-muted-foreground">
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
  const parts = judgmentParts(finding);
  const evidence = (Array.isArray(payload.evidence) ? payload.evidence : []).filter(
    (item): item is Record<string, unknown> => typeof item === "object" && item !== null,
  );

  return (
    <ModelBlock
      source="llm"
      label="Interpretation and proposal"
      model={text(payload.model) || null}
      aside={
        <>
          {verdictChip(finding)}
          {confidence ? <span className="text-xs text-muted-foreground">confidence {confidence}</span> : null}
        </>
      }
    >
      {parts.length === 0 ? (
        <NoteLink repo={repo} id={judgment.id}>
          {judgment.summary}
        </NoteLink>
      ) : (
        <div className="flex max-w-[86ch] flex-col gap-3">
          {parts.map((part) => (
            <div key={part.label} className="flex flex-col gap-0.5">
              <div className="flex items-baseline gap-2">
                <span className="text-sm font-semibold">{part.label}</span>
                <span className="text-xs text-muted-foreground">{part.kind}</span>
              </div>
              <p className="leading-relaxed [overflow-wrap:anywhere]">
                <CodeSpans text={part.value} />
              </p>
            </div>
          ))}
        </div>
      )}

      {verdict === "disputed" ? <p className="text-[13px] text-muted-foreground">The model disputes the finding. The rank stays: no model takes part in the order.</p> : null}
      {verdict === "needs_context" ? <p className="text-[13px] text-muted-foreground">The model could not decide from the evidence it was given.</p> : null}

      <Fold summary="Cited evidence" count={evidence.length}>
        {evidence.length === 0 ? (
          <p className="text-[13px] text-muted-foreground">The judgment cites no note.</p>
        ) : (
          <ul className="m-0 flex list-none flex-col gap-3 p-0">
            {evidence.map((item, index) => {
              const id = text(item.note);
              const cited = notes.get(id);
              const quote = text(item.quote);
              return (
                <li key={`${id}:${index}`} className="flex min-w-0 flex-col gap-1">
                  {id ? (
                    <NoteLink repo={repo} id={id} className="text-[13px]">
                      {cited?.summary || id}
                    </NoteLink>
                  ) : (
                    <span className="text-faint">no note id</span>
                  )}
                  {quote ? (
                    <blockquote
                      className="m-0 overflow-x-auto rounded-md bg-code-bg px-3 py-2 font-mono text-xs whitespace-pre text-code-fg"
                      title="Quote from the cited note, checked word for word by the write gate"
                    >
                      {quote}
                    </blockquote>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </Fold>

      <div>
        <NoteLink repo={repo} id={judgment.id} className="text-[13px]">
          Open the judgment note
        </NoteLink>
      </div>
    </ModelBlock>
  );
}
