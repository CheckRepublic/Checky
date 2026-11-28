import type { ReactNode } from "react";

import { githubUrl } from "@/lib/format";
import { LEVEL_NAME } from "@/lib/levels";
import type { Note, Relation, ThinkerType, TraceChain as Chain, TraceLayer, TraceStep } from "@/lib/types";

import { Chip } from "./Chip";
import { CodeExcerpt } from "./CodeExcerpt";
import { KindChip } from "./KindChip";
import { LevelChip } from "./LevelChip";
import { NoteCard } from "./NoteCard";
import { NoteLink } from "./NoteLink";
import styles from "./TraceChain.module.css";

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
  /** Leaves the code out of the card of the note itself, when the page shows it elsewhere. */
  hideRootCode?: boolean;
}

const MAX_VIA = 3;
/** Notes of one level drawn as cards. The rest of the level is a list of one line per note, so a wide level stays readable. */
const CARDS_PER_LAYER = 8;

function codeOf(note: Note, github: string | undefined): ReactNode {
  if (note.kind !== "code.span") return null;
  const payload = note.payload;
  const text = typeof payload.text === "string" ? payload.text : null;
  const path = typeof payload.path === "string" ? payload.path : note.locator?.path;
  const start = typeof payload.start === "number" ? payload.start : note.locator?.start;
  if (text === null || !path || start == null) return null;
  return (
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
  );
}

/** Sources the exporter counted but did not write, for example thousands of commits. */
function omittedOf(note: Note): ReactNode {
  if (!note.omitted_sources) return null;
  const parts = Object.entries(note.omitted_sources).map(([kind, count]) => `${count.toLocaleString("en-US")} ${kind}`);
  if (parts.length === 0) return null;
  return <p className={styles.unexported}>Built from more sources that are not in the export: {parts.join(", ")}.</p>;
}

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
    <>
      {shown.map((edge, index) => {
        const otherId = direction === "sources" ? edge.from : edge.to;
        const other = known.get(otherId);
        return (
          <span key={index} className={styles.via}>
            <Chip>{phrase(edge)}</Chip>
            {otherId === rootId ? (
              <span className={styles.self}>this note</span>
            ) : (
              <NoteLink repo={repo} id={otherId} className={styles.other}>
                {other?.summary || otherId}
              </NoteLink>
            )}
            {edge.selector ? (
              <code className={styles.selector} title="Selector: the part of the note this relation points at">
                {edge.selector}
              </code>
            ) : null}
          </span>
        );
      })}
      {step.via.length > MAX_VIA ? <span className={styles.viaMore}>+{step.via.length - MAX_VIA} more relations</span> : null}
    </>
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
  return (
    <li className={styles.layer}>
      <div className={styles.rail}>
        {layer.level === null ? <span className={styles.missingLevel}>not exported</span> : <LevelChip level={layer.level} />}
        <span className={styles.levelName}>{layer.level === null ? "" : LEVEL_NAME[layer.level]}</span>
        <span className={styles.count}>
          {layer.steps.length} {layer.steps.length === 1 ? "note" : "notes"}
        </span>
      </div>
      <div className={styles.steps}>
        {layer.steps.slice(0, CARDS_PER_LAYER).map((step) =>
          step.note ? (
            <NoteCard
              key={step.id}
              repo={repo}
              note={step.note}
              thinkerType={thinkerTypes[step.note.thinker]}
              lead={<Lead repo={repo} step={step} direction={chain.direction} rootId={rootId} known={known} />}
            >
              {codeOf(step.note, github)}
              {omittedOf(step.note)}
            </NoteCard>
          ) : (
            <div key={step.id} className={styles.missing}>
              <Lead repo={repo} step={step} direction={chain.direction} rootId={rootId} known={known} />
              <p>
                Note <code>{step.id}</code> is not in the export.
              </p>
            </div>
          ),
        )}
        {layer.steps.length > CARDS_PER_LAYER ? (
          <ul className={styles.lines} aria-label={`${layer.steps.length - CARDS_PER_LAYER} more notes of this level`}>
            {layer.steps.slice(CARDS_PER_LAYER).map((step) => (
              <li key={step.id}>
                {step.note ? <KindChip kind={step.note.kind} /> : null}
                <NoteLink repo={repo} id={step.id}>
                  {step.note?.summary || `${step.id} is not in the export`}
                </NoteLink>
              </li>
            ))}
          </ul>
        ) : null}
        {omitted > 0 ? (
          <p className={styles.omitted}>
            {omitted} more {chain.direction === "sources" ? "sources below" : "notes above"} these notes are not shown.
          </p>
        ) : null}
      </div>
    </li>
  );
}

/**
 * The trace of a note as a ladder of levels. Above the note: what was built on it.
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
    <ol className={styles.trace}>
      {dependents.size > 0 ? (
        <li className={styles.group}>
          <span>Built on this note</span>
          <span className={styles.groupCount}>{dependents.size}</span>
        </li>
      ) : null}
      {dependents.layers.map((layer) => (
        <Layer key={`up-${layer.level}`} layer={layer} chain={dependents} {...shared} />
      ))}
      {dependents.rootOmitted > 0 || dependents.truncated ? (
        <li className={styles.note}>More notes build on this one than are shown here.</li>
      ) : null}

      <li className={`${styles.layer} ${styles.root}`}>
        <div className={styles.rail}>
          <LevelChip level={note.level} />
          <span className={styles.levelName}>{LEVEL_NAME[note.level]}</span>
          <span className={styles.count}>this note</span>
        </div>
        <div className={styles.steps}>
          <NoteCard repo={repo} note={note} thinkerType={thinkerTypes[note.thinker]}>
            {hideRootCode ? null : codeOf(note, github)}
            {omittedOf(note)}
          </NoteCard>
        </div>
      </li>

      {sources.size > 0 ? (
        <li className={styles.group}>
          <span>Built from</span>
          <span className={styles.groupCount}>{sources.size}</span>
        </li>
      ) : (
        <li className={styles.note}>
          {note.level === 0
            ? "This is an observation. It points straight at the source and has nothing below it."
            : "The export holds no derived_from or evidence relation for this note."}
        </li>
      )}
      {sources.layers.map((layer) => (
        <Layer key={`down-${layer.level}`} layer={layer} chain={sources} {...shared} />
      ))}
      {sources.rootOmitted > 0 || sources.truncated ? (
        <li className={styles.note}>This note has more sources than are shown here.</li>
      ) : null}
    </ol>
  );
}
