import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { NoteLink } from "@/components/NoteLink";
import { getManifest } from "@/lib/board";
import { getFindingsById, type Finding } from "@/lib/findings";
import { findingHref, moduleHref } from "@/lib/links";
import { num, str } from "@/lib/payload";
import type { Note } from "@/lib/types";

import styles from "./FindingList.module.css";
import { ScoreFactors } from "./ScoreFactors";

interface FindingListProps {
  repo: string;
  /** Ids of finding.ranked notes (ids of candidates work too), in the order to show. */
  notes: string[];
  /** Reading role. Developer and architect also see the files of a finding. */
  persona?: string;
  /** Only answers can show their historical evidence. */
  replaced?: ReadonlyMap<string, Note>;
}

const MAX_MODULES = 4;
const MAX_FILES = 3;

const baseName = (path: string): string => path.split("/").at(-1) ?? path;

/** Label of the snapshot a finding belongs to, for the links into the map. */
function labelOf(frames: Map<string, string>, finding: Finding): string | undefined {
  return frames.get(finding.frame);
}

function Row({ repo, finding, showFiles, snapshot }: { repo: string; finding: Finding; showFiles: boolean; snapshot?: string }) {
  const claim = finding.judgment ? (typeof finding.judgment.payload.claim === "string" ? finding.judgment.payload.claim : finding.judgment.summary) : "";
  return (
    <li className={`${styles.row} ${finding.notAnalysed || finding.rank === null ? styles.notAnalysed : ""}`}>
      <span className={styles.rank} title={finding.rank === null ? "This finding has no rank" : `Rank ${finding.rank}`}>
        {finding.notAnalysed || finding.rank === null ? "n/a" : finding.rank}
      </span>

      <div className={styles.main}>
        <AppLink href={findingHref(repo, finding.id)} className={styles.title}>
          {finding.title}
        </AppLink>
        <div className={styles.meta}>
          {finding.detector ? <Chip tone="det" title="Detector: deterministic, no model involved">{finding.detector}</Chip> : null}
          {finding.category ? <span className={styles.category}>{finding.category.replace(/_/g, " ")}</span> : null}
          {finding.notAnalysed ? <Chip tone="out">not analysed</Chip> : null}
          {finding.newSince ? (
            <span className={styles.fresh} title={`No finding with this key existed at ${finding.newSince}.`}>
              new since {finding.newSince}
            </span>
          ) : null}
          {finding.modules.length > 0 ? (
            <span className={styles.refs}>
              <span className={styles.refLabel}>{finding.modules.length === 1 ? "module" : "modules"}</span>
              {finding.modules.slice(0, MAX_MODULES).map((name) => (
                <AppLink key={name} href={moduleHref(repo, name, snapshot)} className={styles.ref}>
                  {name}
                </AppLink>
              ))}
              {finding.modules.length > MAX_MODULES ? <span className={styles.rest}>+{finding.modules.length - MAX_MODULES}</span> : null}
            </span>
          ) : null}
          {showFiles && finding.files.length > 0 ? (
            <span className={styles.refs}>
              <span className={styles.refLabel}>{finding.files.length === 1 ? "file" : "files"}</span>
              {finding.files.slice(0, MAX_FILES).map((file) => (
                <span key={file} className={styles.file} title={file}>
                  {baseName(file)}
                </span>
              ))}
              {finding.files.length > MAX_FILES ? <span className={styles.rest}>+{finding.files.length - MAX_FILES}</span> : null}
            </span>
          ) : null}
          {!showFiles && finding.files.length > 0 ? (
            <span className={styles.rest}>
              {finding.files.length} {finding.files.length === 1 ? "file" : "files"}
            </span>
          ) : null}
          <NoteLink repo={repo} id={(finding.ranked ?? finding.candidate)?.id ?? finding.id} className={styles.noteId} />
        </div>
        {finding.judgment && claim ? (
          <p className={styles.claim}>
            <span className={styles.llm} title="Written by an LLM: an interpretation, not a measurement">
              LLM
            </span>
            <NoteLink repo={repo} id={finding.judgment.id} className={styles.claimText} title="Open the judgment note with its trace">
              {claim}
            </NoteLink>
          </p>
        ) : null}
      </div>

      <div className={styles.score}>
        {finding.notAnalysed ? (
          <span className={styles.noScore}>no score</span>
        ) : (
          <>
            <ScoreFactors factors={finding.factors} missing={finding.missing} />
            <span className={styles.number} title="score = severity x reach x activity x confidence">
              {finding.score === null ? "n/a" : finding.score.toFixed(2)}
            </span>
          </>
        )}
      </div>
    </li>
  );
}

/**
 * Findings in a fixed order: rank, title, detector, category, the four score factors,
 * modules and files, and the claim of the model when a judgment exists. Each row opens the finding page.
 */
export async function FindingList({ repo, notes, persona, replaced }: FindingListProps) {
  const [findings, manifest] = await Promise.all([getFindingsById(repo, notes), getManifest(repo)]);
  const byId = new Map<string, Finding>();
  for (const finding of findings) {
    byId.set(finding.id, finding);
    if (finding.candidate) byId.set(finding.candidate.id, finding);
  }
  const frames = new Map((manifest?.snapshots ?? []).map((snapshot) => [snapshot.frame, snapshot.label]));
  const showFiles = persona === "developer" || persona === "architect";
  const seen = new Set<string>();
  const rows = notes.map((id) => {
    const earlier = replaced?.get(id);
    if (earlier) {
      if (seen.has(id)) return null;
      seen.add(id);
      return (
        <li key={id} className={`${styles.row} ${styles.notAnalysed}`}>
          <span className={styles.rank}>{num(earlier.payload.rank) ?? "n/a"}</span>
          <div className={styles.main}>
            <NoteLink repo={repo} id={id} className={styles.title}>
              {str(earlier.payload.title, earlier.summary)}
            </NoteLink>
            <div className={styles.meta}><Chip tone="out">replaced</Chip></div>
          </div>
        </li>
      );
    }
    const finding = byId.get(id);
    if (!finding || seen.has(finding.id)) return null;
    seen.add(finding.id);
    return <Row key={finding.id} repo={repo} finding={finding} showFiles={showFiles} snapshot={labelOf(frames, finding)} />;
  });
  if (!rows.some(Boolean)) return <p className={styles.empty}>No finding in this list.</p>;
  return <ol className={styles.list}>{rows}</ol>;
}
