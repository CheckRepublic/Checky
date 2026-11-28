import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { joinClauses } from "@/lib/chartSummary";
import { ModelText } from "@/components/ModelText";
import type { Verdict } from "@/lib/drift";
import { formatInt } from "@/lib/format";
import type { Note } from "@/lib/types";
import { str } from "@/lib/payload";
import { cn } from "@/lib/utils";

import { VERDICT_READING, counted } from "./shared";

interface PlannedProps {
  repo: string;
  /** All differences of the pair, the number the page header states. */
  total: number;
  /** Of these, the ones that made things worse or better; the rest count as neither. */
  worse: number;
  better: number;
  /** False when the export holds only the listed items, not the full counts. */
  exact: boolean;
  /** Verdicts on the items of this pair. */
  verdicts: readonly Verdict[];
  decisions: readonly Note[];
  /** The lists behind the counts, shown under them. */
  children?: ReactNode;
}

/** More squares than this cannot be told apart, so one square then stands for several differences. */
const MAX_SQUARES = 200;
const COLUMNS = 20;
const CELL = 10;
const GAP = 3;

const SEGMENT: Record<string, string> = {
  intended: "bg-success",
  incidental: "bg-warning-strong",
  against_goal: "bg-destructive",
  goal_unknown: "bg-border-strong",
};
const ORDER = ["intended", "incidental", "against_goal", "goal_unknown"];

type Kind = "worse" | "better" | "neutral";

/** One square of the unit chart. Shape and fill differ, so the three kinds read without colour too. */
function Unit({ kind, x, y }: { kind: Kind; x: number; y: number }) {
  if (kind === "better") return <circle className="fill-success" cx={x + CELL / 2} cy={y + CELL / 2} r={CELL / 2} />;
  if (kind === "worse") return <rect className="fill-destructive" x={x} y={y} width={CELL} height={CELL} rx={2} />;
  return <rect className="fill-none stroke-border-strong" x={x + 0.75} y={y + 0.75} width={CELL - 1.5} height={CELL - 1.5} rx={2} />;
}

function UnitKey({ kind }: { kind: Kind }) {
  return (
    <svg className="size-2.5 shrink-0" viewBox={`0 0 ${CELL} ${CELL}`} aria-hidden="true">
      <Unit kind={kind} x={0} y={0} />
    </svg>
  );
}

/** The caveat of the decision model, from what it had to compare with. */
function caveat(reviewed: number, unclear: number, decisions: readonly Note[]): string {
  const drafts = decisions.filter((note) => str(note.payload.origin) === "derived").length;
  const written = decisions.length - drafts;
  const against =
    written > 0 && drafts > 0
      ? ` and ${counted(written, "written decision", "written decisions")} plus ${counted(drafts, "draft", "drafts")} derived from the history`
      : written > 0
        ? ` and ${counted(written, "written decision", "written decisions")}`
        : drafts > 0
          ? ` and ${counted(drafts, "draft decision", "draft decisions")} derived from the history. None is written down`
          : ". The export holds no written decision to compare with";
  return [
    `The decision model read the ${reviewed === 1 ? "largest difference" : `${formatInt(reviewed)} largest differences`} against the changes merged in ${reviewed === 1 ? "its modules" : "their modules"}${against}.`,
    unclear > 0 ? `For ${formatInt(unclear)} it could not tell the goal.` : "",
  ]
    .filter(Boolean)
    .join(" ");
}

/** How the differences of the pair went, and what the decision model says about the ones it reviewed. */
export function Planned({ repo, total, worse, better, exact, verdicts, decisions, children }: PlannedProps) {
  // Derived from the total, so the chart and the header never disagree, also when the export counts types but not directions.
  const neutral = Math.max(0, total - worse - better);
  const per = total > MAX_SQUARES ? Math.ceil(total / MAX_SQUARES) : 1;
  const squares = (count: number) => (count > 0 ? Math.max(1, Math.round(count / per)) : 0);
  const units: Kind[] = [...Array<Kind>(squares(worse)).fill("worse"), ...Array<Kind>(squares(better)).fill("better"), ...Array<Kind>(squares(neutral)).fill("neutral")];
  const columns = Math.min(COLUMNS, Math.max(1, units.length));
  const rows = Math.ceil(units.length / columns);
  const [one, many] = exact ? ["difference", "differences"] : ["exported difference", "exported differences"];

  const byVerdict = ORDER.map((value) => ({ value, count: verdicts.filter((verdict) => (ORDER.includes(verdict.verdict) ? verdict.verdict : "goal_unknown") === value).length })).filter((entry) => entry.count > 0);
  const reviewed = verdicts.length;
  const unclear = byVerdict.find((entry) => entry.value === "goal_unknown")?.count ?? 0;

  // What Checky reads of the squares and the bar: the directions of the differences, then the verdicts.
  const data = joinClauses([
    total > 0 ? `of ${counted(total, one, many)}, ${formatInt(worse)} made things worse, ${formatInt(better)} better, ${formatInt(neutral)} neither` : "",
    reviewed > 0 ? `of ${counted(reviewed, "reviewed change", "reviewed changes")}, ${byVerdict.map((entry) => `${formatInt(entry.count)} ${VERDICT_READING[entry.value]?.label}`).join(", ")}` : "",
  ]);

  return (
    <div className="flex min-w-0 flex-col gap-5" data-checky-data={data}>
      {total > 0 ? (
        <div className="flex flex-wrap items-center gap-x-7 gap-y-4">
          <svg
            className="block h-auto shrink-0"
            width={columns * (CELL + GAP) - GAP}
            viewBox={`0 0 ${columns * (CELL + GAP) - GAP} ${rows * (CELL + GAP) - GAP}`}
            role="img"
            aria-label={`${counted(total, one, many)}: ${formatInt(worse)} made things worse, ${formatInt(better)} made things better, ${formatInt(neutral)} neither${per > 1 ? `. One square stands for about ${per} differences` : ""}`}
          >
            {units.map((kind, index) => (
              <Unit key={index} kind={kind} x={(index % columns) * (CELL + GAP)} y={Math.floor(index / columns) * (CELL + GAP)} />
            ))}
          </svg>
          <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-[13px]">
            {(
              [
                { kind: "worse", count: worse, words: "made things worse" },
                { kind: "better", count: better, words: "made things better" },
                { kind: "neutral", count: neutral, words: "neither, just different" },
              ] as const
            ).map((entry) => (
              <li key={entry.kind} className="flex items-baseline gap-2">
                <UnitKey kind={entry.kind} />
                <span className="min-w-8 text-right text-base font-semibold text-foreground tabular-nums">{formatInt(entry.count)}</span>
                <span className={cn(entry.kind === "neutral" ? "text-muted-foreground" : "text-foreground")}>{entry.words}</span>
              </li>
            ))}
            {per > 1 ? <li className="text-xs text-faint">One square for about {per} differences</li> : null}
          </ul>
        </div>
      ) : null}
      {children}

      {reviewed > 0 ? (
        <div className="flex flex-col gap-2.5 border-t border-border pt-4">
          <span className="text-[13px] font-semibold text-foreground">{counted(reviewed, "change reviewed", "changes reviewed")}</span>
          <div
            className="flex h-4 gap-0.5 overflow-hidden rounded-[3px]"
            role="img"
            aria-label={`Of ${counted(reviewed, "reviewed change", "reviewed changes")}, ${byVerdict.map((entry) => `${formatInt(entry.count)} ${VERDICT_READING[entry.value]?.label}`).join(", ")}`}
          >
            {byVerdict.map((entry) => (
              <span key={entry.value} className={cn("block h-full", SEGMENT[entry.value])} style={{ width: `${(entry.count / reviewed) * 100}%` }} title={`${formatInt(entry.count)} ${VERDICT_READING[entry.value]?.label}`} />
            ))}
          </div>
          {/* Columns follow the segments, but never get narrower than their label. */}
          <div className="grid gap-x-3" style={{ gridTemplateColumns: byVerdict.map((entry) => `minmax(max-content, ${entry.count}fr)`).join(" ") }}>
            {byVerdict.map((entry) => (
              <span key={entry.value} className="flex flex-col leading-tight">
                <span className="text-base font-semibold text-foreground tabular-nums">{formatInt(entry.count)}</span>
                <span className="text-[13px] text-muted-foreground">{VERDICT_READING[entry.value]?.label}</span>
              </span>
            ))}
          </div>
          <ModelText type="decision_model">
            <p className="text-[13px]">{caveat(reviewed, unclear, decisions)}</p>
          </ModelText>
          {decisions.length > 0 ? (
            <AppLink href={`/${repo}/adrs`} className="self-start text-[13px]">
              See the {decisions.length === 1 ? "decision" : "decisions"}
            </AppLink>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
