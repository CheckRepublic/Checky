import { Fragment, type ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { MODEL_FRAME } from "@/components/ModelText";
import { NoteLink } from "@/components/NoteLink";
import { LabelChip, ResultAction } from "@/components/ResultCard";
import { RankNumeral, ScoreBadge } from "@/components/ScoreBadge";
import { detectorName } from "@/lib/detectors";
import { FACTORS, type Finding } from "@/lib/findings";
import { findingHref, moduleHref } from "@/lib/links";
import type { Persona } from "@/lib/persona";
import { cn } from "@/lib/utils";

/** A label for some findings of the list, for example the ones the briefing names as fix first. */
export interface FindingLabel {
  /** Ids of ranked notes or of candidates. */
  ids: ReadonlySet<string>;
  label: string;
  tip?: ReactNode;
}

const MAX_MODULES = 4;
const MAX_FILES = 3;

const baseName = (path: string): string => path.split("/").at(-1) ?? path;

/** Tokens shorter than this never need a break of their own. */
const LONG_TOKEN = 14;

/**
 * Text with optional line breaks inside long tokens such as "StreamsGroupHeartbeatRequestManager.java": after
 * a slash, underscore or hyphen, before a dot, and between the words of a camel-case name. A phone then breaks
 * "Manager" / ".java" instead of "Manager.ja" / "va". break-words stays as the last resort.
 */
function softBreaks(text: string): ReactNode {
  return text.split(/(\s+)/).map((token, index) =>
    token.length < LONG_TOKEN ? (
      token
    ) : (
      <Fragment key={index}>
        {token
          .split(/(?<=[/_-])|(?=\.[^.])|(?<=[a-z0-9])(?=[A-Z])/)
          .map((part, at) => (at === 0 ? part : [<wbr key={at} />, part]))}
      </Fragment>
    ),
  );
}

// Fixed widths for the score and the action, so rank, title and score line up from card to card.
// Below lg the score and the action share a row under the text.
const CARD = "grid grid-cols-[2.25rem_minmax(0,1fr)] items-start gap-x-4 gap-y-3 rounded-lg bg-card p-4 shadow-card sm:px-5 lg:grid-cols-[2.5rem_minmax(0,1fr)_8rem_12.5rem] lg:gap-x-6 lg:py-5 outline-chart-1 outline-offset-2 transition-[outline-color] data-[linked=true]:outline-2 data-[linked=true]:outline-solid";
const TITLE = "text-base leading-snug font-semibold text-foreground break-words no-underline hover:text-primary hover:underline underline-offset-2";
const MODULE_LINK = "text-muted-foreground underline decoration-border-strong underline-offset-2 hover:text-primary hover:decoration-current";
const ACTION_LINK = "inline-flex h-10 items-center px-5 text-base text-primary no-underline hover:underline underline-offset-2";

function scoreTitle(finding: Finding): string {
  const factors = FACTORS.map((factor) => {
    const value = finding.factors[factor];
    const text = typeof value === "number" ? value.toFixed(2) : "not set";
    return `${factor.charAt(0).toUpperCase()}${factor.slice(1)} ${text}${finding.missing.includes(factor) ? " (default, not measured)" : ""}`;
  });
  return ["score = severity × reach × activity × confidence", ...factors].join("\n");
}

function labelled(label: FindingLabel | undefined, finding: Finding): boolean {
  if (!label) return false;
  return [finding.id, finding.ranked?.id, finding.candidate?.id, finding.detailOmitted?.id].some((id) => id !== undefined && label.ids.has(id));
}

/** "Hotspot in clients and server": the detector in plain words and the modules, each linked to its map view. */
function MetaLine({ repo, finding, snapshot, showFiles }: { repo: string; finding: Finding; snapshot?: string; showFiles: boolean }) {
  const modules = finding.modules.slice(0, MAX_MODULES);
  const more = finding.modules.length - modules.length;
  const detector = finding.detector ? detectorName(finding.detector) : "";
  const files = showFiles ? finding.files.slice(0, MAX_FILES) : [];
  if (!detector && modules.length === 0 && files.length === 0) return null;
  return (
    <p className="text-sm text-muted-foreground [overflow-wrap:anywhere]">
      {detector ? <span title="Detector: deterministic, no model involved">{detector}</span> : null}
      {modules.length > 0 ? (
        <>
          {detector ? " in " : "In "}
          {modules.map((name, index) => (
            <Fragment key={name}>
              {index > 0 ? (index === modules.length - 1 && more === 0 ? " and " : ", ") : null}
              <AppLink href={moduleHref(repo, name, snapshot)} className={MODULE_LINK}>
                {name}
              </AppLink>
            </Fragment>
          ))}
          {more > 0 ? <span className="text-faint"> +{more}</span> : null}
        </>
      ) : null}
      {files.length > 0 ? (
        <>
          {detector || modules.length > 0 ? (
            <span aria-hidden="true" className="px-1.5 text-faint">
              ·
            </span>
          ) : null}
          {files.map((file, index) => (
            <Fragment key={file}>
              {index > 0 ? ", " : null}
              <span className="font-mono text-[13px] text-foreground" title={file}>
                {baseName(file)}
              </span>
            </Fragment>
          ))}
          {finding.files.length > MAX_FILES ? <span className="text-faint"> +{finding.files.length - MAX_FILES}</span> : null}
        </>
      ) : null}
    </p>
  );
}

function Card({ repo, finding, snapshot, showFiles, label, primary }: { repo: string; finding: Finding; snapshot?: string; showFiles: boolean; label?: FindingLabel; primary: boolean }) {
  const claim = finding.judgment ? (typeof finding.judgment.payload.claim === "string" ? finding.judgment.payload.claim : finding.judgment.summary) : "";
  const noteId = (finding.ranked ?? finding.candidate)?.id ?? finding.id;
  const href = findingHref(repo, finding.id);
  // One chip at most. "Not analysed" goes first: without it the entry could pass for a finding about the code.
  const chip = finding.notAnalysed ? (
    <Chip tone="warning">not analysed</Chip>
  ) : labelled(label, finding) && label ? (
    <LabelChip tip={label.tip}>{label.label}</LabelChip>
  ) : finding.newSince ? (
    <LabelChip tone="neutral" title={`No finding with this key existed at ${finding.newSince}.`}>
      new since {finding.newSince}
    </LabelChip>
  ) : null;

  return (
    // The chart marks the card of the dot under the pointer through this attribute, and reads it back to mark the dot.
    <li className={CARD} data-finding-card={finding.id}>
      {finding.notAnalysed || finding.rank === null ? (
        <span className="w-9 pt-1 text-right font-mono text-xs text-faint" title={finding.notAnalysed ? "Not analysed, so it has no rank" : "This finding has no rank"}>
          n/a
        </span>
      ) : (
        <RankNumeral rank={finding.rank} />
      )}

      <div className="flex min-w-0 flex-col gap-1.5 lg:self-center">
        <AppLink href={href} className={TITLE} title={noteId}>
          {softBreaks(finding.title)}
        </AppLink>
        {chip ? (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
            <MetaLine repo={repo} finding={finding} snapshot={snapshot} showFiles={showFiles} />
            {chip}
          </div>
        ) : (
          <MetaLine repo={repo} finding={finding} snapshot={snapshot} showFiles={showFiles} />
        )}
        {finding.judgment && claim ? (
          // On a phone the tag sits above the claim, so the claim gets the full width for its two lines.
          <p
            className={cn("mt-1.5 flex max-w-full min-w-0 flex-col items-start gap-1 self-start rounded-r-md px-2.5 py-1.5 text-sm sm:flex-row sm:items-baseline sm:gap-2", MODEL_FRAME.llm)}
            title="Written by a model: an interpretation, not a measurement"
          >
            <Chip tone="llm" className="shrink-0">
              Model says
            </Chip>
            <NoteLink repo={repo} id={finding.judgment.id} className="line-clamp-2 max-w-full min-w-0 break-words text-foreground no-underline hover:text-primary hover:underline" title="Open the judgment note with its trace">
              {softBreaks(claim)}
            </NoteLink>
          </p>
        ) : null}
      </div>

      {/* Below lg one row under the text; from lg on the wrapper dissolves and its two children take the last two columns. */}
      <div className="col-span-2 flex items-center justify-between gap-4 lg:contents">
        <div className="flex lg:justify-end lg:self-center">
          {finding.notAnalysed || finding.score === null ? (
            <span className="text-sm text-faint">no score</span>
          ) : (
            // The factors are in the hover text only; the finding page shows them in full.
            <span title={scoreTitle(finding)}>
              <ScoreBadge score={finding.score} className="max-lg:items-start max-lg:text-left" />
            </span>
          )}
        </div>
        <div className="flex shrink-0 justify-end lg:self-center">
          {primary ? (
            <ResultAction href={href} className="w-auto md:min-w-0 lg:min-w-[200px]">
              Show evidence
            </ResultAction>
          ) : (
            <AppLink href={href} className={ACTION_LINK}>
              Show evidence
            </AppLink>
          )}
        </div>
      </div>
    </li>
  );
}

interface ResultListProps {
  repo: string;
  findings: readonly Finding[];
  persona: Persona;
  /** Label of the snapshot each finding belongs to, for the links into the map. */
  snapshotOf: (finding: Finding) => string | undefined;
  label?: FindingLabel;
  /** Give the first card the page's one primary button. Every other card has the same action as a link. */
  primaryFirst?: boolean;
}

/** The calm result cards of the findings page. Everything else about a finding is on its own page. */
export function ResultList({ repo, findings, persona, snapshotOf, label, primaryFirst = false }: ResultListProps) {
  // Developers and architects work in files, so their cards name them.
  const showFiles = persona === "developer" || persona === "architect";
  return (
    <ol className="m-0 flex list-none flex-col gap-3 p-0">
      {findings.map((finding, index) => (
        <Card key={finding.id} repo={repo} finding={finding} snapshot={snapshotOf(finding)} showFiles={showFiles} label={label} primary={primaryFirst && index === 0} />
      ))}
    </ol>
  );
}
