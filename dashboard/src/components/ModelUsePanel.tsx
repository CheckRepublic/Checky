import type { ReactNode } from "react";

import { Fold } from "@/components/Fold";
import { Panel } from "@/components/Panel";
import { ShareBar } from "@/components/ShareBar";
import { ThinkerChip, ThinkerTypeChip } from "@/components/ThinkerChip";
import { statValue } from "@/components/Tiles";
import { subTitle } from "@/components/type";
import { formatCompact, formatFineShare, formatInt, formatPercent, shortCommit } from "@/lib/format";
import type { CatalogThinker, HeadSource } from "@/lib/types";
import { cn } from "@/lib/utils";

const LANGUAGE: Record<string, string> = { java: "Java", typescript: "TypeScript", tsx: "TSX", javascript: "JavaScript", python: "Python" };

function listed(items: string[]): string {
  return items.length < 2 ? (items[0] ?? "") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;
}

/** Like formatPercent, but a share just short of all does not round up to "100%" when a model wrote some notes. */
const notesShare = (share: number) => (share >= 0.995 && share < 1 ? ">99%" : formatPercent(share));

interface ModelUsePanelProps {
  /** Input tokens of the analysis shown, the same number as the tile. */
  sent: number;
  source: HeadSource | null;
  thinkers: CatalogThinker[] | null;
  /** Thinker ids in the order of the "Runs per thinker" table, so both lists read the same way. */
  order: string[];
  /** Notes of current runs, and those of them a feeder or a deterministic thinker wrote, as the tile counts them. */
  notes: number;
  withoutModel: number;
}

function Group({ title, thinkers }: { title: ReactNode; thinkers: CatalogThinker[] }) {
  if (thinkers.length === 0) return null;
  return (
    <section className="flex max-w-[52rem] flex-col gap-1">
      <h3 className={cn("m-0", subTitle)}>{title}</h3>
      <ul className="m-0 flex list-none flex-col divide-y p-0 text-[13px]">
        {thinkers.map((thinker) => (
          <li key={thinker.id} className="flex flex-col items-start gap-1 py-2.5 sm:grid sm:grid-cols-[9.5rem_minmax(0,1fr)] sm:gap-3">
            <ThinkerChip thinker={thinker.id} type={thinker.type} className="shrink-0" />
            <span className="max-w-[78ch] text-muted-foreground">{thinker.model_use}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/**
 * The yardstick for the token count: the naive approach would send every source file to a model, so the
 * tokens sent stand next to an estimate of that (docs/adr/0264). Older exports lack the source size or the
 * catalogue, and the panel then leaves out what it cannot state rather than guess it.
 */
export function ModelUsePanel({ sent, source, thinkers, order, notes, withoutModel }: ModelUsePanelProps) {
  const whole = source && source.tokens_estimate > 0 ? source : null;
  if (!whole && !thinkers) return null;
  const share = whole ? sent / whole.tokens_estimate : 0;
  const rank = new Map(order.map((id, position) => [id, position]));
  // thinkers that did not run go last, as in the table below
  const byTable = (a: CatalogThinker, b: CatalogThinker) =>
    (rank.get(a.id) ?? Number.MAX_SAFE_INTEGER) - (rank.get(b.id) ?? Number.MAX_SAFE_INTEGER) || a.id.localeCompare(b.id);
  const llm = (thinkers ?? []).filter((thinker) => thinker.type === "llm").sort(byTable);
  const decision = (thinkers ?? []).filter((thinker) => thinker.type === "decision_model").sort(byTable);
  const users = llm.length + decision.length;
  const none = (thinkers?.length ?? 0) - users;
  const languages = whole ? listed(Object.keys(whole.languages).map((language) => LANGUAGE[language] ?? language)) : "";
  const baseline = whole ? `about ${formatCompact(whole.tokens_estimate)} tokens in every source file` : "";

  return (
    <Panel
      data-checky-target="model-use"
      title="Model use"
      description={whole ? "tokens sent to a model" : "thinkers that use a model"}
      info={
        <>
          Sent: the input tokens of the runs whose output is shown, the same number as the Input tokens tile.
          {whole ? (
            <>
              {" "}
              Every source file: the {formatInt(whole.files)} {languages} files at {whole.label} ({shortCommit(whole.commit)}), tests and generated code included. The estimate is
              their bytes divided by four. No tokenizer read them. What was sent is not a part of these files: it also holds pull request texts, and the same code can go to a model in
              more than one run.
            </>
          ) : null}
          {thinkers ? " The thinkers are the whole catalogue, also those that did not run here. The Runs tile counts the thinkers that ran." : null}
        </>
      }
    >
      {whole ? (
        <div className="flex flex-col gap-3">
          {sent > 0 ? (
            <p className="m-0 flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <span className={statValue}>{formatFineShare(share)}</span>
              <span className="text-sm leading-snug text-foreground">of the tokens it would take to send every source file once</span>
            </p>
          ) : (
            <p className="m-0 text-sm leading-snug font-medium text-foreground">No tokens were sent to a model in these runs.</p>
          )}
          <div className="flex flex-col gap-1.5">
            {/* The track is the baseline here, not empty space, so it takes the border tone to stay visible on a dark card.
                The fill keeps a few pixels at one percent, so the bar does not read as empty. */}
            {sent > 0 ? <ShareBar share={share} className="h-2.5 flex-none bg-border" fillClassName="min-w-1" /> : null}
            <div className="flex flex-col gap-x-6 gap-y-0.5 text-[13px] sm:flex-row sm:items-baseline sm:justify-between">
              {sent > 0 ? (
                <span>
                  <span className="font-semibold tabular-nums">{formatInt(sent)}</span> tokens sent to a model
                </span>
              ) : null}
              <span className="text-muted-foreground sm:text-right">
                {baseline} <span className="text-faint">(estimate, tests included)</span>
              </span>
            </div>
          </div>
        </div>
      ) : null}

      <p className="m-0 text-[15px] leading-snug font-medium text-foreground">No model changes the set or the order of the findings.</p>

      {thinkers ? (
        <div className="flex flex-col gap-2 border-t pt-3">
          <p className="m-0 text-[13px] text-foreground">
            Of the <span className="tabular-nums">{formatInt(thinkers.length)}</span> thinkers in the catalogue, the steps of the analysis, <span className="tabular-nums">{formatInt(users)}</span>{" "}
            {users === 1 ? "uses" : "use"} a model and <span className="tabular-nums">{formatInt(none)}</span> {none === 1 ? "uses" : "use"} none.
          </p>
          {users > 0 || notes > 0 ? (
            <Fold summary="Thinkers that use a model" contentClassName="gap-4">
              <Group
                title={
                  <>
                    <ThinkerTypeChip type="llm" /> writes text, to read as a draft{"\u00a0"}<span className="font-normal text-faint tabular-nums">{llm.length}</span>
                  </>
                }
                thinkers={llm}
              />
              <Group
                title={
                  <>
                    <ThinkerTypeChip type="decision_model" /> answers fixed, typed questions{"\u00a0"}<span className="font-normal text-faint tabular-nums">{decision.length}</span>
                  </>
                }
                thinkers={decision}
              />
              {notes > 0 ? (
                <p className="m-0 text-[13px] text-muted-foreground">
                  {notesShare(withoutModel / notes)} of the notes these runs wrote (<span className="tabular-nums">{formatInt(withoutModel)}</span> of{" "}
                  <span className="tabular-nums">{formatInt(notes)}</span>) come from a thinker that uses no model.
                </p>
              ) : null}
            </Fold>
          ) : null}
        </div>
      ) : null}
    </Panel>
  );
}
