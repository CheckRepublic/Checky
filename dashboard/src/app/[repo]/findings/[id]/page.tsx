import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { CodeExcerpt } from "@/components/CodeExcerpt";
import { DataTable, type Column } from "@/components/DataTable";
import { NoteCard } from "@/components/NoteCard";
import { NoteLink } from "@/components/NoteLink";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { PayloadView } from "@/components/PayloadView";
import { TraceChain } from "@/components/TraceChain";
import { JudgmentView } from "@/components/views/JudgmentView";
import { formatMeasure, isStructured, measureLabel } from "@/components/views/Measures";
import { MiniGraph } from "@/components/views/MiniGraph";
import { ModelBlock } from "@/components/views/ModelBlock";
import { ScoreFactors } from "@/components/views/ScoreFactors";
import { getManifest, getNoteIndex, getRelations, traceChain, traceDependents } from "@/lib/board";
import { FACTORS, getFinding, getFindings } from "@/lib/findings";
import { githubUrl, lineRange, thinkerTypes } from "@/lib/format";
import { fileUrl, getModuleGraph, parseSelector } from "@/lib/graph";
import { RELATION_LABEL } from "@/lib/levels";
import { findingsHref, mapHref, moduleHref } from "@/lib/links";
import { pickSnapshot } from "@/lib/snapshots";
import type { Note, Relation } from "@/lib/types";

import styles from "./page.module.css";

type Props = PageProps<"/[repo]/findings/[id]">;

export async function generateMetadata(props: Props): Promise<Metadata> {
  const { repo, id } = await props.params;
  const finding = await getFinding(repo, id);
  return { title: finding ? `Finding: ${finding.title}` : "Finding" };
}

/** Kinds that count as "related": decisions, rules, drift and the notes that group findings. */
const RELATED_KINDS = new Set(["rule", "adr", "drift.item", "drift.verdict", "drift.changepoint", "topic", "change", "git.commit", "github.pull_request", "github.issue"]);

const SECTIONS = [
  ["statement", "Statement"],
  ["measurement", "Measurement"],
  ["graph", "Graph"],
  ["code", "Code"],
  ["interpretation", "Interpretation"],
  ["related", "Related"],
  ["trace", "Trace"],
] as const;

interface Related {
  note: Note;
  /** How the note is tied to the finding, for example "violates". */
  ties: { label: string; via: string; direction: "out" | "in"; strong: boolean }[];
}

/** Excerpts shown open. A finding with more keeps the rest folded, so the page stays readable. */
const OPEN_SPANS = 6;
/** Excerpts of one file shown open. */
const OPEN_SPANS_PER_FILE = 3;
/** Rows of a long list shown before "Show more". */
const OPEN_ROWS = 8;
const OPEN_EDGES = 12;

const text = (value: unknown): string => (typeof value === "string" ? value : "");
const plural = (count: number, one: string, many: string): string => `${count} ${count === 1 ? one : many}`;

/** The name of a file, with its folder when another file of the list has the same name. */
function fileLabel(file: string, all: readonly string[]): string {
  const parts = file.split("/");
  const name = parts.at(-1) ?? file;
  return all.filter((other) => other.split("/").at(-1) === name).length > 1 ? parts.slice(-2).join("/") : name;
}

const numberText = (value: unknown, digits = 2): string => (typeof value === "number" ? value.toFixed(digits) : "not set");

export default async function FindingPage(props: Props) {
  const { repo, id } = await props.params;
  const finding = await getFinding(repo, id);
  if (!finding) notFound();

  const anchor = (finding.ranked ?? finding.candidate)!;
  const [manifest, index, relations] = await Promise.all([getManifest(repo), getNoteIndex(repo), getRelations(repo)]);
  const snapshot = manifest?.snapshots.find((entry) => entry.frame === finding.frame) ?? null;
  const [graph, inSnapshot, sources, dependents] = await Promise.all([
    snapshot ? getModuleGraph(repo, snapshot.label) : Promise.resolve(null),
    snapshot ? getFindings(repo, snapshot.label) : Promise.resolve(null),
    traceChain(repo, anchor.id),
    traceDependents(repo, anchor.id),
  ]);
  const types = thinkerTypes(manifest);
  const github = manifest?.github;
  const commit = snapshot?.commit ?? "";
  const rankedTotal = inSnapshot?.ranked.length ?? 0;

  // Measurement: the metric notes the candidate or the ranking was computed from.
  const core = [finding.candidate, finding.ranked].filter((note): note is Note => note !== null);
  const metricNotes = new Map<string, Note>();
  for (const note of core) {
    for (const relation of relations.outgoing(note.id)) {
      const target = index.get(relation.to);
      if (target?.kind === "metric.value") metricNotes.set(target.id, target);
    }
  }
  const metrics = [...metricNotes.values()].sort(
    (a, b) => text(a.payload.metric).localeCompare(text(b.payload.metric)) || (a.subject[0]?.ref ?? "").localeCompare(b.subject[0]?.ref ?? ""),
  );

  // Code: every code.span note the candidate points to with an "evidence" relation.
  const spans: Note[] = [];
  if (finding.candidate) {
    const seen = new Set<string>();
    for (const relation of relations.outgoing(finding.candidate.id)) {
      const target = index.get(relation.to);
      if (relation.type === "evidence" && target?.kind === "code.span" && !seen.has(target.id)) {
        seen.add(target.id);
        spans.push(target);
      }
    }
  }
  // The detector lists its places in the order of their weight. The excerpts keep that order and are grouped by file.
  const place = new Map(finding.locations.map((location, position) => [`${location.path}:${location.start}`, position]));
  const placeOf = (note: Note): number => place.get(`${text(note.payload.path)}:${String(note.payload.start)}`) ?? Number.POSITIVE_INFINITY;
  spans.sort(
    (a, b) => placeOf(a) - placeOf(b) || text(a.payload.path).localeCompare(text(b.payload.path)) || Number(a.payload.start ?? 0) - Number(b.payload.start ?? 0),
  );
  const covered = new Set(spans.map((note) => `${text(note.payload.path)}:${String(note.payload.start)}`));
  const bareLocations = finding.locations.filter((location) => !covered.has(`${location.path}:${location.start}`));
  const spanFiles: { path: string; spans: Note[] }[] = [];
  for (const note of spans) {
    const path = text(note.payload.path) || (note.locator?.path ?? "");
    const group = spanFiles.find((entry) => entry.path === path);
    if (group) group.spans.push(note);
    else spanFiles.push({ path, spans: [note] });
  }
  // The first excerpts are open, at most three per file. The rest is folded, file by file.
  let budget = OPEN_SPANS;
  const openFiles: { path: string; open: Note[]; folded: Note[] }[] = [];
  const foldedFiles: { path: string; spans: Note[] }[] = [];
  for (const group of spanFiles) {
    if (budget <= 0) {
      foldedFiles.push(group);
      continue;
    }
    const open = group.spans.slice(0, Math.min(OPEN_SPANS_PER_FILE, budget));
    budget -= open.length;
    openFiles.push({ path: group.path, open, folded: group.spans.slice(open.length) });
  }
  const foldedSpans = spans.length - openFiles.reduce((sum, group) => sum + group.open.length, 0);

  // Observations behind the finding that are no excerpt: what a scanner reported, with the place it names.
  const observations: Note[] = [];
  if (finding.candidate) {
    const seen = new Set<string>();
    for (const relation of relations.outgoing(finding.candidate.id)) {
      const target = index.get(relation.to);
      if (relation.type === "evidence" && target && target.level === 0 && target.kind !== "code.span" && !seen.has(target.id)) {
        seen.add(target.id);
        observations.push(target);
      }
    }
    observations.sort((a, b) => (a.locator?.path ?? "").localeCompare(b.locator?.path ?? "") || a.id.localeCompare(b.id));
  }
  const rawDetails = finding.candidate?.payload.details;
  // Measured values that are a table of their own (the thinnest links of a file cycle) are drawn with the details.
  const details: Record<string, unknown> = {
    ...Object.fromEntries(Object.entries(finding.measures).filter(([, value]) => isStructured(value))),
    ...(typeof rawDetails === "object" && rawDetails !== null && !Array.isArray(rawDetails) ? (rawDetails as Record<string, unknown>) : {}),
  };
  const longDetails = Object.values(details).some((value) => Array.isArray(value) && value.length > OPEN_ROWS);

  // Graph: the modules of the finding and the ends of the edges it names.
  const selectors = finding.selectors.map((selector) => ({ selector, edge: parseSelector(selector) }));
  const moduleEdges = selectors.filter((entry) => entry.edge && graph?.byName.has(entry.edge.src) && graph.byName.has(entry.edge.dst));
  const otherSelectors = selectors.filter((entry) => !moduleEdges.includes(entry));
  const involved = [...new Set([...finding.modules, ...moduleEdges.flatMap((entry) => [entry.edge!.src, entry.edge!.dst])])];

  // Related: decisions, rules and drift notes one relation away, plus the verdicts on related drift items.
  const related = new Map<string, Related>();
  const own = new Set([finding.candidate?.id, finding.ranked?.id, finding.judgment?.id, finding.triage?.id].filter((value): value is string => Boolean(value)));
  const nameOf = (noteId: string): string =>
    noteId === finding.candidate?.id ? "the candidate" : noteId === finding.ranked?.id ? "the ranked finding" : noteId === finding.judgment?.id ? "the judgment" : "the triage";
  const tie = (note: Note, relation: Relation, direction: "out" | "in", via: string) => {
    const entry = related.get(note.id) ?? { note, ties: [] };
    const label = RELATION_LABEL[relation.type]?.out ?? relation.type;
    if (!entry.ties.some((item) => item.label === label && item.via === via && item.direction === direction)) {
      entry.ties.push({ label, via, direction, strong: relation.type === "violates" });
    }
    related.set(note.id, entry);
  };
  for (const noteId of own) {
    for (const relation of relations.outgoing(noteId)) {
      const other = index.get(relation.to);
      if (other && !own.has(other.id) && RELATED_KINDS.has(other.kind)) tie(other, relation, "out", nameOf(noteId));
    }
    for (const relation of relations.incoming(noteId)) {
      const other = index.get(relation.from);
      if (other && !own.has(other.id) && RELATED_KINDS.has(other.kind)) tie(other, relation, "in", nameOf(noteId));
    }
  }
  for (const entry of [...related.values()]) {
    if (entry.note.kind !== "drift.item") continue;
    for (const relation of relations.incoming(entry.note.id)) {
      const other = index.get(relation.from);
      if (other?.kind === "drift.verdict") tie(other, relation, "in", "a related drift item");
    }
  }
  const relatedList = [...related.values()].sort(
    (a, b) =>
      Number(b.ties.some((item) => item.strong)) - Number(a.ties.some((item) => item.strong)) ||
      a.note.kind.localeCompare(b.note.kind) ||
      a.note.id.localeCompare(b.note.id),
  );

  // Judgments of this snapshot that the write gate refused. They cannot be matched to one finding.
  const refused = (manifest?.runs ?? [])
    .filter((run) => run.current && run.type === "llm" && run.frame_key === finding.frame && run.rejected > 0)
    .reduce((sum, run) => sum + run.rejected, 0);

  const triage = finding.triage;
  const present = FACTORS.filter((factor) => typeof finding.factors[factor] === "number");

  const measureRows = Object.entries(finding.measures).filter(([, value]) => !isStructured(value));
  const measureColumns: Column<[string, unknown]>[] = [
    { id: "name", header: "Measure", cell: ([key]) => measureLabel(key) },
    { id: "value", header: "Value", numeric: true, cell: ([, value]) => formatMeasure(value) },
  ];
  const metricColumns: Column<Note>[] = [
    { id: "metric", header: "Metric", nowrap: true, cell: (row) => <span className="mono">{text(row.payload.metric)}</span> },
    {
      id: "subject",
      header: "Of",
      cell: (row) => {
        const subject = row.subject[0];
        if (row.payload.scope === "file_table") return <span className="muted">table over all files</span>;
        return subject?.type === "module" ? (
          <AppLink href={moduleHref(repo, subject.ref, snapshot?.label)} className="mono">
            {subject.ref}
          </AppLink>
        ) : (
          <span className="mono">{subject?.ref ?? ""}</span>
        );
      },
    },
    {
      id: "value",
      header: "Value",
      numeric: true,
      cell: (row) =>
        row.payload.scope === "file_table" ? (
          <span title="Number of rows in the table">{formatMeasure(row.payload.value)} rows</span>
        ) : (
          <>
            {formatMeasure(row.payload.value)}
            {text(row.payload.unit) ? <span className={styles.unit}> {text(row.payload.unit)}</span> : null}
          </>
        ),
    },
    { id: "note", header: "Note", cell: (row) => <NoteLink repo={repo} id={row.id}>{row.summary || row.id}</NoteLink> },
  ];

  const edgeRow = (entry: (typeof moduleEdges)[number]) => {
    const weight = graph?.edgeByKey.get(`${entry.edge!.src}->${entry.edge!.dst}`)?.weight;
    return (
      <li key={entry.selector}>
        <AppLink href={mapHref(repo, { snapshot: snapshot?.label, highlight: involved.slice(0, 40), edge: entry.selector })} className="mono">
          {entry.edge!.src} → {entry.edge!.dst}
        </AppLink>
        <span className="num muted">{weight === undefined ? "not an edge of this graph" : plural(weight, "reference", "references")}</span>
      </li>
    );
  };
  const excerpt = (note: Note) => {
    const payload = note.payload;
    const start = typeof payload.start === "number" ? payload.start : (note.locator?.start ?? 1);
    const fullEnd = typeof payload.full_end === "number" ? payload.full_end : null;
    return (
      <div key={note.id} className={styles.span}>
        <div className={styles.spanHead}>
          {text(payload.role) ? <span className={styles.role}>{text(payload.role)}</span> : null}
          <NoteLink repo={repo} id={note.id} />
        </div>
        <CodeExcerpt
          path={text(payload.path) || (note.locator?.path ?? "")}
          start={start}
          end={typeof payload.end === "number" ? payload.end : note.locator?.end}
          text={text(payload.text)}
          language={text(payload.language) || null}
          commit={text(payload.commit) || note.locator?.commit}
          url={text(payload.url) || githubUrl(github, note.locator)}
          maxLines={40}
        />
        {payload.cut === true && fullEnd !== null ? (
          <p className={styles.small}>The place goes on to line {fullEnd}. The board stores the first lines of a long place.</p>
        ) : null}
      </div>
    );
  };
  const fileHead = (path: string, count: number) => {
    const url = fileUrl(github, commit, path);
    return (
      <h3 className={styles.fileHead}>
        {url ? (
          <a href={url} target="_blank" rel="noreferrer" className="mono" title={path}>
            {path}
          </a>
        ) : (
          <span className="mono">{path}</span>
        )}
        <span className={styles.count}>{plural(count, "excerpt", "excerpts")}</span>
      </h3>
    );
  };

  return (
    <div className="stack">
      <PageHeader
        eyebrow={
          <>
            <AppLink href={findingsHref(repo, { snapshot: snapshot?.label === pickSnapshot(manifest)?.label ? undefined : snapshot?.label })}>Findings</AppLink>
            {finding.detector ? <Chip tone="det" title="Detector: deterministic, no model involved">{finding.detector}</Chip> : null}
            {finding.category ? <span>{finding.category.replace(/_/g, " ")}</span> : null}
            {finding.notAnalysed ? <Chip tone="out">not analysed</Chip> : null}
          </>
        }
        title={finding.title}
        meta={
          <>
            {finding.ranked ? (
              <span>
                ranked <NoteLink repo={repo} id={finding.ranked.id} />
              </span>
            ) : null}
            {finding.candidate ? (
              <span>
                candidate <NoteLink repo={repo} id={finding.candidate.id} />
              </span>
            ) : finding.detailOmitted ? (
              <span>
                candidate <NoteLink repo={repo} id={finding.detailOmitted.id} />, without detail in the export
              </span>
            ) : null}
            {snapshot ? <span>snapshot {snapshot.label}</span> : null}
          </>
        }
      />

      <nav className={styles.steps} aria-label="Sections of this page">
        {SECTIONS.map(([anchorId, label], position) => (
          <a key={anchorId} href={`#${anchorId}`} className={styles.step}>
            <span className={styles.stepNumber}>{position + 1}</span>
            {label}
          </a>
        ))}
      </nav>

      {finding.notAnalysed ? (
        <p className={styles.warning}>
          This entry says that a source was missing, so nothing was analysed. It is not a statement about the code, and it does not mean that there is no problem.
        </p>
      ) : null}

      <div className="grid">
        <Panel id="statement" title="Statement" tag={finding.rank !== null && !finding.notAnalysed ? "why it has this rank" : "no rank"} span={5}>
          <div className={styles.rank}>
            <span className={styles.rankNumber}>{finding.notAnalysed || finding.rank === null ? "n/a" : finding.rank}</span>
            <span className={styles.rankText}>
              {finding.notAnalysed ? "not analysed" : finding.rank === null ? "not ranked" : `rank${rankedTotal > 0 ? ` of ${rankedTotal} ranked findings` : ""}`}
              {snapshot ? <span className="faint"> at {snapshot.label}</span> : null}
            </span>
          </div>
          <p className={styles.summary}>{(finding.candidate ?? finding.detailOmitted ?? anchor).summary}</p>
          {finding.detailOmitted ? (
            <p className="muted">
              The export holds no measures, places and code for this finding of an earlier snapshot. They are on the board. Rank, score and factors below are complete.
            </p>
          ) : null}
          {finding.notAnalysed ? (
            <p className="muted">Nothing was analysed, so this entry has no score and no place in the order.</p>
          ) : present.length > 0 ? (
            <>
              <p className={styles.formula}>
                <span className={styles.formulaName}>score</span> = severity × reach × activity × confidence
                <br />
                <b>{numberText(finding.score)}</b> = {FACTORS.map((factor) => numberText(finding.factors[factor])).join(" × ")}
              </p>
              <ScoreFactors factors={finding.factors} missing={finding.missing} layout="rows" explain />
              {finding.missing.length > 0 ? (
                <p className={styles.hint}>
                  {finding.missing.join(", ")} could not be computed for this finding. The default value 0.50 was used, so the rank is less certain.
                </p>
              ) : null}
              <p className={styles.small}>No model takes part in the score or in the order.</p>
            </>
          ) : (
            <p className="muted">The export holds no score for this finding.</p>
          )}
          {finding.modules.length > 0 || finding.files.length > 0 ? (
            <dl className={styles.where}>
              {finding.modules.length > 0 ? (
                <div>
                  <dt>Modules</dt>
                  <dd>
                    {finding.modules.map((name) => (
                      <AppLink key={name} href={moduleHref(repo, name, snapshot?.label)} className="mono">
                        {name}
                      </AppLink>
                    ))}
                  </dd>
                </div>
              ) : null}
              {finding.files.length > 0 ? (
                <div>
                  <dt>Files</dt>
                  <dd>
                    {finding.files.slice(0, 8).map((file) => {
                      const url = fileUrl(github, commit, file);
                      return url ? (
                        <a key={file} href={url} target="_blank" rel="noreferrer" className="mono" title={file}>
                          {fileLabel(file, finding.files)}
                        </a>
                      ) : (
                        <span key={file} className="mono" title={file}>
                          {fileLabel(file, finding.files)}
                        </span>
                      );
                    })}
                    {finding.files.length > 8 ? <span className="faint">+{finding.files.length - 8}</span> : null}
                  </dd>
                </div>
              ) : null}
            </dl>
          ) : null}
        </Panel>

        <Panel id="measurement" title="Measurement" tag={finding.detector ? `measured by the detector ${finding.detector}` : undefined} span={7} flush>
          <DataTable columns={measureColumns} rows={measureRows} rowKey={([key]) => key} empty={finding.detailOmitted ? "The measured values of this finding are not in the export." : "The candidate carries no measured value."} />
          {Object.keys(details).length === 0 ? null : longDetails ? (
            // A long list, for example every edge of a cycle, stays folded: the graph below shows the same edges.
            <details className={styles.fold}>
              <summary>Show what the detector also recorded: {Object.keys(details).map((key) => key.replace(/_/g, " ")).join(", ")}</summary>
              <div className={styles.details}>
                <PayloadView repo={repo} value={details} notes={index} />
              </div>
            </details>
          ) : (
            <>
              <div className={styles.sub}>
                <h3 className={styles.subTitle}>What the detector also recorded</h3>
              </div>
              <div className={styles.details}>
                <PayloadView repo={repo} value={details} notes={index} />
              </div>
            </>
          )}
          <div className={styles.sub}>
            <h3 className={styles.subTitle}>
              Metric notes behind it <span className={styles.count}>{metrics.length}</span>
            </h3>
          </div>
          <DataTable columns={metricColumns} rows={metrics.slice(0, OPEN_ROWS)} rowKey={(row) => row.id} empty={finding.detailOmitted ? "The links of this finding to its metric notes are not in the export." : "No metric note is linked to this finding."} />
          {metrics.length > OPEN_ROWS ? (
            <details className={styles.fold}>
              <summary>Show {plural(metrics.length - OPEN_ROWS, "more metric note", "more metric notes")}</summary>
              <DataTable columns={metricColumns} rows={metrics.slice(OPEN_ROWS)} rowKey={(row) => row.id} />
            </details>
          ) : null}
        </Panel>

        <Panel
          id="graph"
          title="Graph"
          tag={graph ? `${plural(involved.length, "module", "modules")}, ${plural(moduleEdges.length, "edge", "edges")} named by the finding` : undefined}
          actions={
            involved.length > 0 && graph ? (
              <AppLink href={mapHref(repo, { snapshot: snapshot?.label, highlight: involved })} className={styles.action}>
                Show in the map
              </AppLink>
            ) : undefined
          }
        >
          {!graph ? (
            <p className="muted">The export holds no dependency graph for the snapshot of this finding.</p>
          ) : involved.length === 0 ? (
            <p className="muted">This finding names no module, so there is no part of the graph to show.</p>
          ) : (
            <>
              <MiniGraph repo={repo} graph={graph} modules={involved} highlight={moduleEdges.map((entry) => entry.selector)} snapshot={snapshot?.label} />
              {moduleEdges.length > 0 ? <ul className={styles.edgeGrid}>{moduleEdges.slice(0, OPEN_EDGES).map(edgeRow)}</ul> : null}
              {moduleEdges.length > OPEN_EDGES ? (
                <details className={styles.foldPlain}>
                  <summary>Show {plural(moduleEdges.length - OPEN_EDGES, "more edge", "more edges")} named by the finding</summary>
                  <ul className={styles.edgeGrid}>{moduleEdges.slice(OPEN_EDGES).map(edgeRow)}</ul>
                </details>
              ) : null}
              <p className={styles.small}>
                Source: <NoteLink repo={repo} id={graph.note.id}>{graph.note.summary || graph.note.id}</NoteLink>
              </p>
            </>
          )}
          {otherSelectors.length > 0 ? (
            <p className={styles.small}>
              Selectors that are no module edge of this graph:{" "}
              {otherSelectors.map((entry) => (
                <code key={entry.selector} className={styles.selector}>
                  {entry.selector}
                </code>
              ))}
            </p>
          ) : null}
        </Panel>

        <Panel
          id="code"
          title="Code"
          tag={
            spans.length > 0
              ? `${plural(spans.length, "excerpt", "excerpts")} in ${plural(spanFiles.length, "file", "files")}, as stored on the board${foldedSpans > 0 ? `, ${foldedSpans} folded` : ""}`
              : undefined
          }
        >
          {spans.length === 0 && bareLocations.length === 0 && observations.length === 0 ? (
            <p className="muted">
              {finding.notAnalysed
                ? "Nothing was analysed, so there is no line of code to show."
                : finding.detailOmitted
                  ? "The places and the code of this finding are not in the export. The export keeps them for the first 20 findings of an earlier snapshot."
                  : "This finding points at modules or files as a whole and names no single line."}
            </p>
          ) : null}
          {foldedSpans > 0 ? (
            <ol className={styles.places} aria-label="All places of this finding">
              {spanFiles.map((group) => (
                <li key={group.path}>
                  <span className={`mono ${styles.placePath}`} title={group.path}>
                    {fileLabel(
                      group.path,
                      spanFiles.map((entry) => entry.path),
                    )}
                  </span>
                  <span className={styles.placeLines}>
                    {group.spans.map((note) => {
                      const url = text(note.payload.url) || githubUrl(github, note.locator);
                      const lines = lineRange(Number(note.payload.start ?? note.locator?.start ?? 0), Number(note.payload.end ?? note.locator?.end ?? 0));
                      return url ? (
                        <a key={note.id} href={url} target="_blank" rel="noreferrer" className="mono" title={text(note.payload.role) || undefined}>
                          {lines}
                        </a>
                      ) : (
                        <span key={note.id} className="mono">
                          {lines}
                        </span>
                      );
                    })}
                  </span>
                </li>
              ))}
            </ol>
          ) : null}
          {openFiles.map((group) => (
            <section key={group.path} className={styles.file}>
              {spanFiles.length > 1 || group.folded.length > 0 ? fileHead(group.path, group.open.length + group.folded.length) : null}
              {group.open.map(excerpt)}
              {group.folded.length > 0 ? (
                <details className={styles.foldPlain}>
                  <summary>Show {plural(group.folded.length, "more excerpt", "more excerpts")} of this file</summary>
                  <div className={styles.file}>{group.folded.map(excerpt)}</div>
                </details>
              ) : null}
            </section>
          ))}
          {foldedFiles.length > 0 ? (
            <details className={styles.foldPlain}>
              <summary>
                Show{" "}
                {plural(
                  foldedFiles.reduce((sum, group) => sum + group.spans.length, 0),
                  "more excerpt",
                  "more excerpts",
                )}{" "}
                in {plural(foldedFiles.length, "more file", "more files")}
              </summary>
              {foldedFiles.map((group) => (
                <section key={group.path} className={styles.file}>
                  {fileHead(group.path, group.spans.length)}
                  {group.spans.map(excerpt)}
                </section>
              ))}
            </details>
          ) : null}
          {observations.length > 0 ? (
            <div className={styles.bare}>
              <h3 className={styles.subTitle}>Reported places</h3>
              <ul className={styles.edges}>
                {observations.map((note) => {
                  const url = githubUrl(github, note.locator);
                  const label = note.locator?.path ? `${note.locator.path}${note.locator.start != null ? ` ${lineRange(note.locator.start, note.locator.end)}` : ""}` : note.kind;
                  return (
                    <li key={note.id}>
                      {url ? (
                        <a href={url} target="_blank" rel="noreferrer" className="mono">
                          {label}
                        </a>
                      ) : (
                        <span className="mono">{label}</span>
                      )}
                      <NoteLink repo={repo} id={note.id}>
                        {note.summary || note.id}
                      </NoteLink>
                    </li>
                  );
                })}
              </ul>
            </div>
          ) : null}
          {bareLocations.length > 0 ? (
            <div className={styles.bare}>
              <h3 className={styles.subTitle}>Places without an excerpt on the board</h3>
              <ul className={styles.edges}>
                {bareLocations.map((location) => {
                  const url = github && commit ? githubUrl(github, { commit, path: location.path, start: location.start, end: location.end }) : null;
                  const label = `${location.path} ${lineRange(location.start, location.end)}`;
                  return (
                    <li key={`${location.path}:${location.start}`}>
                      {url ? (
                        <a href={url} target="_blank" rel="noreferrer" className="mono">
                          {label}
                        </a>
                      ) : (
                        <span className="mono">{label}</span>
                      )}
                      {location.role ? <span className="muted">{location.role}</span> : null}
                    </li>
                  );
                })}
              </ul>
            </div>
          ) : null}
        </Panel>

        <Panel id="interpretation" title="Interpretation and proposal" tag="written by models, checked against the evidence, not part of the rank">
          {triage ? (
            <ModelBlock source="dm" label="Pre-sorting" model={text(triage.payload.model) || null}>
              <dl className={styles.triage}>
                <div>
                  <dt>Plausible</dt>
                  <dd>{numberText(triage.payload.plausible)}</dd>
                </div>
                <div>
                  <dt>Severity</dt>
                  <dd>{numberText(triage.payload.severity_score)}</dd>
                </div>
                <div>
                  <dt>Confidence of the severity</dt>
                  <dd>{numberText(triage.payload.severity_confidence)}</dd>
                </div>
                <div>
                  <dt>Note</dt>
                  <dd>
                    <NoteLink repo={repo} id={triage.id} />
                  </dd>
                </div>
              </dl>
            </ModelBlock>
          ) : (
            <p className={styles.small}>No pre-sorting by the decision model for this finding.</p>
          )}
          <JudgmentView repo={repo} finding={finding} detail notes={index} />
          {!finding.judgment && !finding.rejectedJudgment && refused > 0 ? (
            <p className={styles.small}>
              The write gate refused {refused} {refused === 1 ? "judgment" : "judgments"} of this snapshot. The export does not say which findings they were about.{" "}
              <AppLink href={`/${repo}/runs`}>Runs and cost</AppLink>
            </p>
          ) : null}
        </Panel>

        <Panel id="related" title="Related" tag="decisions, rules and drift tied to this finding">
          {relatedList.length === 0 ? (
            <p className="muted">No decision, rule or drift note is tied to this finding.</p>
          ) : (
            <div className={styles.cards}>
              {relatedList.map((entry) => (
                <NoteCard
                  key={entry.note.id}
                  repo={repo}
                  note={entry.note}
                  thinkerType={types[entry.note.thinker]}
                  lead={entry.ties.map((item) => (
                    <span key={`${item.direction}:${item.label}:${item.via}`} className={styles.tie}>
                      <span>{item.direction === "out" ? item.via : "this note"}</span>
                      <Chip tone={item.strong ? "out" : "neutral"}>{item.label}</Chip>
                      <span>{item.direction === "out" ? "this note" : item.via}</span>
                    </span>
                  ))}
                />
              ))}
            </div>
          )}
        </Panel>

        <Panel id="trace" title="Trace" tag="derived_from and evidence, level by level down to E0">
          <TraceChain repo={repo} note={anchor} sources={sources} dependents={dependents} thinkerTypes={types} github={github} />
        </Panel>
      </div>
    </div>
  );
}
