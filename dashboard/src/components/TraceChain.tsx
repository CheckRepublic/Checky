import type { ReactNode } from "react";

import { formatDate, githubUrl } from "@/lib/format";
import { LEVEL_NAME } from "@/lib/levels";
import type { Note, Relation, ThinkerType, TraceChain as Chain, TraceLayer, TraceStep } from "@/lib/types";
import { cn } from "@/lib/utils";

import { CodeExcerpt } from "./CodeExcerpt";
import { Fold } from "./Fold";
import { LevelChip } from "./LevelChip";
import { NoteLink } from "./NoteLink";

interface TraceChainProps {
  repo: string;
  /** The note the page is about. */
  note: Note;
  /** Result of traceChain: what the note was built from. */
  sources: Chain;
  /** Result of traceDependents: what was built on the note. */
  dependents: Chain;
  thinkerTypes: Record<string, ThinkerType>;
  /** "owner/name" on GitHub, to link code excerpts. */
  github?: string;
  /** Leaves the code out of the row of the note itself, when the page shows it elsewhere. */
  hideRootCode?: boolean;
}

const MAX_VIA = 3;
/** Notes of one level shown open. The rest of a wide level is folded, so the ladder stays scannable. */
const OPEN_PER_LAYER = 4;

function codeOf(note: Note, github: string | undefined): ReactNode {
  if (note.kind !== "code.span") return null;
  const payload = note.payload;
  const text = typeof payload.text === "string" ? payload.text : null;
  const path = typeof payload.path === "string" ? payload.path : note.locator?.path;
  const start = typeof payload.start === "number" ? payload.start : note.locator?.start;
  if (text === null || !path || start == null) return null;
  const lines = text.replace(/\n$/, "").split("\n").length;
  return (
    <Fold summary="Show code" count={`${lines} ${lines === 1 ? "line" : "lines"}`}>
      <CodeExcerpt
        path={path}
        start={start}
        end={typeof payload.end === "number" ? payload.end : note.locator?.end}
        text={text}
        language={typeof payload.language === "string" ? payload.language : null}
        commit={typeof payload.commit === "string" ? payload.commit : note.locator?.commit}
        url={(typeof payload.url === "string" && payload.url) || githubUrl(github, note.locator)}
        maxLines={14}
      />
    </Fold>
  );
}

/** Sources the exporter counted but did not write, for example thousands of commits. */
function omittedOf(note: Note): ReactNode {
  if (!note.omitted_sources) return null;
  const parts = Object.entries(note.omitted_sources).map(([kind, count]) => `${count.toLocaleString("en-US")} ${kind}`);
  if (parts.length === 0) return null;
  return <p className="text-xs text-muted-foreground">Built from more sources that are not in the export: {parts.join(", ")}.</p>;
}

const Dot = () => (
  <span aria-hidden="true" className="text-faint">
    ·
  </span>
);

/** Says how a note in the chain is tied to the note next to it. */
function Lead({
  repo,
  step,
  direction,
  rootId,
  known,
}: {
  repo: string;
  step: TraceStep;
  direction: Chain["direction"];
  rootId: string;
  known: Map<string, Note>;
}) {
  const phrase = (edge: Relation) => {
    if (direction === "sources") return edge.type === "evidence" ? "evidence for" : "source of";
    return edge.type === "evidence" ? "uses as evidence" : "derived from";
  };
  const shown = step.via.slice(0, MAX_VIA);

  return (
    <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-muted-foreground">
      {shown.map((edge, index) => {
        const otherId = direction === "sources" ? edge.from : edge.to;
        const other = known.get(otherId);
        return (
          <span key={index} className="inline-flex max-w-full min-w-0 items-center gap-1.5">
            <span className="shrink-0">{phrase(edge)}</span>
            {otherId === rootId ? (
              <span className="shrink-0 font-medium text-foreground">this note</span>
            ) : (
              <NoteLink repo={repo} id={otherId} className="max-w-[34ch] min-w-0 truncate text-muted-foreground hover:text-primary">
                {other?.summary || otherId}
              </NoteLink>
            )}
            {edge.selector ? (
              <code className="shrink-0 rounded-sm bg-muted px-1 text-[11px]" title="Selector: the part of the note this relation points at">
                {edge.selector}
              </code>
            ) : null}
          </span>
        );
      })}
      {step.via.length > MAX_VIA ? <span className="text-faint">+{step.via.length - MAX_VIA} more relations</span> : null}
    </div>
  );
}

/** One note of the ladder: the summary as a link, one quiet meta line, and its code folded away. */
function Step({ repo, note, thinkerType, lead, children }: { repo: string; note: Note; thinkerType?: ThinkerType; lead?: ReactNode; children?: ReactNode }) {
  return (
    <li className="flex min-w-0 flex-col gap-1">
      {lead}
      <NoteLink repo={repo} id={note.id} className="text-sm leading-snug font-medium [overflow-wrap:anywhere]">
        {note.summary || "(no summary)"}
      </NoteLink>
      <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs text-faint">
        <span className="font-mono">{note.kind}</span>
        {note.thinker ? (
          <>
            <Dot />
            <span className={cn("font-mono", thinkerType === "llm" && "text-llm", thinkerType === "decision_model" && "text-dm")}>{note.thinker}</span>
          </>
        ) : null}
        {note.status !== "active" ? (
          <>
            <Dot />
            <span className={cn(note.status === "rejected" && "text-destructive")}>{note.status}</span>
          </>
        ) : null}
        {note.confidence !== null ? (
          <>
            <Dot />
            <span className="tabular-nums">conf {note.confidence.toFixed(2)}</span>
          </>
        ) : null}
        {note.valid_from ? (
          <>
            <Dot />
            <span className="tabular-nums">{formatDate(note.valid_from)}</span>
          </>
        ) : null}
      </div>
      {children}
    </li>
  );
}

/** The marker on the rail and the heading of one level. */
function Rung({ level, label, count, root = false }: { level: TraceLayer["level"]; label: ReactNode; count: ReactNode; root?: boolean }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {level === null ? (
        <span className="rounded-full border border-dashed px-2 py-0.5 text-xs text-faint">not exported</span>
      ) : (
        <LevelChip level={level} className={cn("ring-4", root ? "bg-secondary text-secondary-foreground ring-accent" : "ring-card")} />
      )}
      <span className="text-sm font-semibold text-foreground">{label}</span>
      <span className={cn("text-xs tabular-nums", root ? "font-medium text-foreground" : "text-faint")}>{count}</span>
    </div>
  );
}

function Layer({
  repo,
  layer,
  chain,
  rootId,
  known,
  thinkerTypes,
  github,
}: {
  repo: string;
  layer: TraceLayer;
  chain: Chain;
  rootId: string;
  known: Map<string, Note>;
  thinkerTypes: Record<string, ThinkerType>;
  github?: string;
}) {
  const omitted = layer.steps.reduce((sum, step) => sum + step.omitted, 0);
  const row = (step: TraceStep) => {
    const lead = <Lead repo={repo} step={step} direction={chain.direction} rootId={rootId} known={known} />;
    return step.note ? (
      <Step key={step.id} repo={repo} note={step.note} thinkerType={thinkerTypes[step.note.thinker]} lead={lead}>
        {codeOf(step.note, github)}
        {omittedOf(step.note)}
      </Step>
    ) : (
      <li key={step.id} className="flex min-w-0 flex-col gap-1">
        {lead}
        <p className="text-[13px] text-muted-foreground">
          Note <code>{step.id}</code> is not in the export.
        </p>
      </li>
    );
  };
  const open = layer.steps.slice(0, OPEN_PER_LAYER);
  const rest = layer.steps.slice(OPEN_PER_LAYER);
  return (
    <li className="relative flex flex-col gap-3 py-3">
      <Rung
        level={layer.level}
        label={layer.level === null ? "" : LEVEL_NAME[layer.level]}
        count={`${layer.steps.length} ${layer.steps.length === 1 ? "note" : "notes"}`}
      />
      <div className="flex min-w-0 flex-col gap-3 pl-12">
        <ul className="m-0 flex list-none flex-col gap-3.5 p-0">{open.map(row)}</ul>
        {rest.length > 0 ? (
          <Fold summary={`Show ${rest.length} more ${rest.length === 1 ? "note" : "notes"} of this level`}>
            <ul className="m-0 flex list-none flex-col gap-3.5 p-0">{rest.map(row)}</ul>
          </Fold>
        ) : null}
        {omitted > 0 ? (
          <p className="text-xs text-muted-foreground">
            {omitted} more {chain.direction === "sources" ? "sources below" : "notes above"} these notes are not shown.
          </p>
        ) : null}
      </div>
    </li>
  );
}

function Divider({ children }: { children: ReactNode }) {
  return <li className="relative pt-3 pl-12 text-[13px] font-medium text-muted-foreground">{children}</li>;
}

/**
 * The trace of a note as a vertical stepper of levels. Above the note: what was built on it.
 * Below: what it was built from, down to the observations on E0.
 */
export function TraceChain({ repo, note, sources, dependents, thinkerTypes, github, hideRootCode = false }: TraceChainProps) {
  const known = new Map<string, Note>([[note.id, note]]);
  for (const chain of [sources, dependents]) {
    for (const layer of chain.layers) {
      for (const step of layer.steps) {
        if (step.note) known.set(step.id, step.note);
      }
    }
  }
  const shared = { repo, rootId: note.id, known, thinkerTypes, github };

  return (
    // The rail runs behind the level chips; each chip's ring in the card colour cuts it, so the steps read as stops on one line.
    <ol className="relative m-0 flex list-none flex-col p-0 before:absolute before:top-4 before:bottom-4 before:left-[18px] before:w-0.5 before:rounded-full before:bg-border">
      {dependents.size > 0 ? (
        <Divider>
          Built on this note <span className="font-normal text-faint tabular-nums">{dependents.size}</span>
        </Divider>
      ) : null}
      {dependents.layers.map((layer) => (
        <Layer key={`up-${layer.level}`} layer={layer} chain={dependents} {...shared} />
      ))}
      {dependents.rootOmitted > 0 || dependents.truncated ? <Divider>More notes build on this one than are shown here.</Divider> : null}

      <li className="relative my-2 flex flex-col gap-3 rounded-lg bg-accent py-3 pr-4">
        <Rung level={note.level} label={LEVEL_NAME[note.level]} count="this note" root />
        <ul className="m-0 flex list-none flex-col p-0 pl-12">
          <Step repo={repo} note={note} thinkerType={thinkerTypes[note.thinker]}>
            {hideRootCode ? null : codeOf(note, github)}
            {omittedOf(note)}
          </Step>
        </ul>
      </li>

      {sources.size > 0 ? (
        <Divider>
          Built from <span className="font-normal text-faint tabular-nums">{sources.size}</span>
        </Divider>
      ) : (
        <Divider>
          <span className="font-normal">
            {note.level === 0
              ? "This is an observation. It points straight at the source and has nothing below it."
              : "The export holds no derived_from or evidence relation for this note."}
          </span>
        </Divider>
      )}
      {sources.layers.map((layer) => (
        <Layer key={`down-${layer.level}`} layer={layer} chain={sources} {...shared} />
      ))}
      {sources.rootOmitted > 0 || sources.truncated ? <Divider>This note has more sources than are shown here.</Divider> : null}
    </ol>
  );
}
