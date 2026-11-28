import { TriangleAlert } from "lucide-react";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { Chip } from "@/components/Chip";
import { CodeExcerpt } from "@/components/CodeExcerpt";
import { DataTable, type Column } from "@/components/DataTable";
import { Fold } from "@/components/Fold";
import { HashTabs, type HashTab } from "@/components/HashTabs";
import { ModelText } from "@/components/ModelText";
import { NoteCard } from "@/components/NoteCard";
import { NoteLink } from "@/components/NoteLink";
import { PageGrid } from "@/components/PageGrid";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { PayloadView } from "@/components/PayloadView";
import { RankNumeral, ScoreCard } from "@/components/ScoreBadge";
import { TraceChain } from "@/components/TraceChain";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from "@/components/ui/breadcrumb";
import { Button } from "@/components/ui/button";
import { ThinkerTypeChip } from "@/components/ThinkerChip";
import { formatMeasure, isStructured, measureRows } from "@/components/views/Measures";
import { MiniGraph } from "@/components/views/MiniGraph";
import { ModelBlock } from "@/components/views/ModelBlock";
import { ScoreFactors } from "@/components/views/ScoreFactors";
import { getManifest, getNoteIndex, getNotes, getRelations, traceChain, traceDependents } from "@/lib/board";
import { FACTORS, getFinding, getFindings } from "@/lib/findings";
import { githubUrl, lineRange, thinkerTypes } from "@/lib/format";
import { fileUrl, getModuleGraph, parseSelector } from "@/lib/graph";
import { RELATION_LABEL } from "@/lib/levels";
import { findingsHref, mapHref, moduleHref } from "@/lib/links";
import { CodeSpans } from "@/components/CodeSpans";
import { readReview } from "@/lib/review";
import { pickSnapshot } from "@/lib/snapshots";
import { rec } from "@/lib/payload";
import type { Note, Relation } from "@/lib/types";

import { Judgment, judgmentParts, verdictChip } from "./Judgment";
import { PullRequests, reviewEvidence } from "./PullRequests";
import { Triage } from "./Triage";

type Props = PageProps<"/[repo]/findings/[id]">;

export async function generateMetadata(props: Props): Promise<Metadata> {
  const { repo, id } = await props.params;
  const finding = await getFinding(repo, id);
  return { title: finding ? `Finding: ${finding.title}` : "Finding" };
}

/** Kinds that count as "related": decisions, rules, drift, the notes that group findings, and changes with their review. */
const RELATED_KINDS = new Set(["rule", "adr", "drift.item", "drift.verdict", "drift.changepoint", "topic", "change", "change.review", "git.commit", "github.pull_request", "github.issue"]);

interface Related {
  note: Note;
  /** How the note is tied to the finding, for example "violates". */
  ties: { label: string; via: string; direction: "out" | "in"; strong: boolean }[];
}

/** Excerpts shown open. A finding with more keeps the rest folded, so the page stays readable. */
const OPEN_SPANS = 6;
/** Excerpts of one file shown open. */
const OPEN_SPANS_PER_FILE = 3;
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

const Dot = () => <span aria-hidden="true">·</span>;

/** A small heading inside a panel. */
const SubTitle = ({ children }: { children: ReactNode }) => <h3 className="text-sm font-semibold text-foreground">{children}</h3>;

/** One labelled row of a definition list, label on the left. */
function Def({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[72px_minmax(0,1fr)] items-baseline gap-3">
      <dt className="text-[13px] text-muted-foreground">{label}</dt>
      <dd className="m-0 flex min-w-0 flex-wrap gap-x-3 gap-y-0.5">{children}</dd>
    </div>
  );
}

export default async function FindingPage(props: Props) {
  const { repo, id } = await props.params;
  const finding = await getFinding(repo, id);
  if (!finding) notFound();

  const anchor = (finding.ranked ?? finding.candidate)!;
  const [manifest, index, relations] = await Promise.all([getManifest(repo), getNoteIndex(repo), getRelations(repo)]);
  const snapshot = manifest?.snapshots.find((entry) => entry.frame === finding.frame) ?? null;
  const [graph, inSnapshot, sources, dependents, reports] = await Promise.all([
    snapshot ? getModuleGraph(repo, snapshot.label) : Promise.resolve(null),
    snapshot ? getFindings(repo, snapshot.label) : Promise.resolve(null),
    traceChain(repo, anchor.id),
    traceDependents(repo, anchor.id),
    getNotes(repo, "cohort.report"),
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
  // Pull requests: the review notes the candidate cites, in the order the detector weighed them.
  const reviewNotes: Note[] = [];
  if (finding.candidate) {
    for (const relation of relations.outgoing(finding.candidate.id)) {
      const target = index.get(relation.to);
      if (relation.type === "evidence" && target?.kind === "change.review" && !reviewNotes.some((note) => note.id === target.id)) reviewNotes.push(target);
    }
  }
  const rawDetails = finding.candidate?.payload.details;
  // Measured values that are a table of their own (the thinnest links of a file cycle) are drawn with the details.
  const details: Record<string, unknown> = {
    ...Object.fromEntries(Object.entries(finding.measures).filter(([, value]) => isStructured(value))),
    ...(typeof rawDetails === "object" && rawDetails !== null && !Array.isArray(rawDetails) ? (rawDetails as Record<string, unknown>) : {}),
  };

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
  const claim = judgmentParts(finding).find((part) => part.label === "Claim");

  const measureList = measureRows(Object.fromEntries(Object.entries(finding.measures).filter(([, value]) => !isStructured(value))), finding.detector);
  const measureColumns: Column<(typeof measureList)[number]>[] = [
    { id: "name", header: "Measure", cell: (row) => row.label },
    { id: "value", header: "Value", numeric: true, cell: (row) => row.value },
  ];
  // The risk and the next step a detector states itself, without a model (detector.review writes them).
  const stated = [
    { label: "Why it matters", value: text(finding.candidate?.payload.impact) },
    { label: "What to do", value: text(finding.candidate?.payload.action) },
  ].filter((part) => part.value.length > 0);
  const orderedReviews = reviewEvidence(reviewNotes, rec(finding.candidate?.payload.details).pull_requests, finding.modules[0]);
  const trendHref = reports.some((note) => readReview(note.payload) !== null) ? `/${repo}/bonus#review` : null;
  const metricColumns: Column<Note>[] = [
    { id: "metric", header: "Metric", nowrap: true, cell: (row) => <span className="font-mono text-[13px]">{text(row.payload.metric)}</span> },
    {
      id: "subject",
      header: "Of",
      cell: (row) => {
        const subject = row.subject[0];
        if (row.payload.scope === "file_table") return <span className="text-muted-foreground">all files</span>;
        return subject?.type === "module" ? (
          <AppLink href={moduleHref(repo, subject.ref, snapshot?.label)} className="font-mono text-[13px] no-underline hover:underline">
            {subject.ref}
          </AppLink>
        ) : (
          <span className="font-mono text-[13px]">{subject?.ref ?? ""}</span>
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
            {text(row.payload.unit) ? <span className="font-sans text-xs text-faint"> {text(row.payload.unit)}</span> : null}
          </>
        ),
    },
    {
      id: "note",
      header: "Note",
      cell: (row) => (
        <NoteLink repo={repo} id={row.id}>
          {row.summary || row.id}
        </NoteLink>
      ),
    },
  ];

  const edgeRow = (entry: (typeof moduleEdges)[number]) => {
    const weight = graph?.edgeByKey.get(`${entry.edge!.src}->${entry.edge!.dst}`)?.weight;
    return (
      <li key={entry.selector} className="flex flex-wrap items-baseline justify-between gap-x-3 py-1">
        <AppLink
          href={mapHref(repo, { snapshot: snapshot?.label, highlight: involved.slice(0, 40), edge: entry.selector })}
          className="font-mono text-[13px] no-underline hover:underline"
        >
          {entry.edge!.src} → {entry.edge!.dst}
        </AppLink>
        <span className="text-xs text-muted-foreground tabular-nums">
          {weight === undefined ? "not an edge of this graph" : plural(weight, "reference", "references")}
        </span>
      </li>
    );
  };
  const excerpt = (note: Note) => {
    const payload = note.payload;
    const start = typeof payload.start === "number" ? payload.start : (note.locator?.start ?? 1);
    const fullEnd = typeof payload.full_end === "number" ? payload.full_end : null;
    return (
      <div key={note.id} className="flex min-w-0 flex-col gap-1.5">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3">
          {text(payload.role) ? <span className="text-sm font-medium first-letter:uppercase">{text(payload.role)}</span> : <span />}
          <NoteLink repo={repo} id={note.id} className="text-faint hover:text-primary" />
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
          <p className="text-xs text-muted-foreground">The place goes on to line {fullEnd}. The board stores the first lines of a long place.</p>
        ) : null}
      </div>
    );
  };
  const fileHead = (path: string, count: number) => {
    const url = fileUrl(github, commit, path);
    return (
      <h3 className="flex flex-wrap items-baseline gap-x-2.5 text-sm font-semibold [overflow-wrap:anywhere]">
        {url ? (
          <a href={url} target="_blank" rel="noreferrer" className="font-mono text-[13px] no-underline hover:underline" title={path}>
            {path}
          </a>
        ) : (
          <span className="font-mono text-[13px]">{path}</span>
        )}
        <span className="text-xs font-normal text-faint">{plural(count, "excerpt", "excerpts")}</span>
      </h3>
    );
  };
  const placeList = (items: { key: string; label: string; url: string | null; extra: ReactNode }[]) => (
    <ul className="m-0 flex list-none flex-col p-0">
      {items.map((item) => (
        <li key={item.key} className="flex flex-wrap items-baseline justify-between gap-x-3 border-b py-1.5 text-[13px] last:border-0">
          {item.url ? (
            <a href={item.url} target="_blank" rel="noreferrer" className="font-mono no-underline hover:underline">
              {item.label}
            </a>
          ) : (
            <span className="font-mono">{item.label}</span>
          )}
          {item.extra}
        </li>
      ))}
    </ul>
  );

  const hasCode = spans.length > 0 || bareLocations.length > 0 || observations.length > 0;
  const hasGraph = graph !== null && involved.length > 0;
  const rankText = finding.notAnalysed ? "Not analysed" : finding.rank === null ? "Not ranked" : `Rank ${finding.rank}${rankedTotal > 0 ? ` of ${rankedTotal}` : ""}`;
  const listHref = findingsHref(repo, { snapshot: snapshot?.label === pickSnapshot(manifest)?.label ? undefined : snapshot?.label });

  // Sections without content get no tab. Their anchor still lands on a short line in the overview, so old #links resolve.
  const absent: { id: string; text: string }[] = [];
  if (!hasCode) {
    absent.push({
      id: "code",
      text: finding.notAnalysed
        ? "Nothing was analysed, so there is no line of code to show."
        : finding.detailOmitted
          ? "The places and the code of this finding are not in the export. The export keeps them for the first 20 findings of an earlier snapshot."
          : "This finding points at modules or files as a whole and names no single line.",
    });
  }
  if (!hasGraph) {
    absent.push({
      id: "graph",
      text: !graph ? "The export holds no dependency graph for the snapshot of this finding." : "This finding names no module, so there is no part of the graph to show.",
    });
  }
  if (relatedList.length === 0) absent.push({ id: "related", text: "No decision, rule, drift or change note is tied to this finding." });

  const statementPanel = (
    <Panel
      id="statement"
      title="Why it ranks here"
      span={5}
      info={
        present.length > 0 && !finding.notAnalysed ? (
          <>
            score = severity × reach × activity × confidence
            <br />
            {numberText(finding.score)} = {FACTORS.map((factor) => numberText(finding.factors[factor])).join(" × ")}
            <br />
            No model takes part in the score or in the order.
          </>
        ) : undefined
      }
    >
      <div className="flex items-baseline gap-3">
        {finding.rank !== null && !finding.notAnalysed ? <RankNumeral rank={finding.rank} className="w-auto" /> : null}
        <span className="text-[13px] text-muted-foreground">
          {finding.notAnalysed ? "not analysed" : finding.rank === null ? "not ranked" : rankedTotal > 0 ? `of ${rankedTotal} ranked findings` : "rank"}
          {snapshot ? ` at ${snapshot.label}` : null}
        </span>
      </div>
      <p className="text-[15px] leading-relaxed">{(finding.candidate ?? finding.detailOmitted ?? anchor).summary}</p>
      {stated.length > 0 ? (
        <div className="flex min-w-0 flex-col gap-2 rounded-lg bg-muted px-3.5 py-2.5">
          <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
            <ThinkerTypeChip type="deterministic" />
            <span className="text-xs text-muted-foreground">stated by the detector from its measures, no model</span>
          </span>
          {stated.map((part) => (
            <div key={part.label} className="flex flex-col gap-0.5">
              <span className="text-sm font-semibold">{part.label}</span>
              <p className="text-[14px] leading-relaxed [overflow-wrap:anywhere]">{part.value}</p>
            </div>
          ))}
        </div>
      ) : null}
      {finding.notAnalysed ? (
        <p className="text-[13px] text-muted-foreground">Nothing was analysed, so this entry has no score and no place in the order.</p>
      ) : present.length > 0 ? (
        <>
          <ScoreFactors factors={finding.factors} missing={finding.missing} layout="rows" score={finding.score} />
          {finding.missing.length > 0 ? (
            <p className="text-xs text-muted-foreground">
              {finding.missing.join(", ")} could not be computed for this finding. The default value 0.50 was used, so the rank is less certain.
            </p>
          ) : null}
        </>
      ) : (
        <p className="text-[13px] text-muted-foreground">The export holds no score for this finding.</p>
      )}
      {claim ? (
        <ModelText model={text(finding.judgment?.payload.model) || undefined} note="what the model says">
          <p className="line-clamp-3">
            <CodeSpans text={claim.value} />
          </p>
          <a href="#interpretation" className="text-[13px] no-underline hover:underline">
            Read the full interpretation
          </a>
        </ModelText>
      ) : null}
      {absent.length > 0 ? (
        <ul className="m-0 flex list-none flex-col gap-1 border-t p-0 pt-3 text-xs text-muted-foreground">
          {absent.map((entry) => (
            <li key={entry.id} id={entry.id} className="scroll-mt-24">
              {entry.text}
            </li>
          ))}
        </ul>
      ) : null}
    </Panel>
  );

  const measurementPanel = (
    <Panel id="measurement" title="Where and what was measured" description={finding.detector ? `Measured by ${finding.detector}` : undefined} span={7} flush>
      {finding.modules.length > 0 || finding.files.length > 0 ? (
        <dl className="m-0 flex flex-col gap-1.5 px-5 pb-4">
          {finding.modules.length > 0 ? (
            <Def label="Modules">
              {finding.modules.map((name) => (
                <AppLink key={name} href={moduleHref(repo, name, snapshot?.label)} className="font-mono text-[13px] no-underline hover:underline">
                  {name}
                </AppLink>
              ))}
            </Def>
          ) : null}
          {finding.files.length > 0 ? (
            <Def label="Files">
              {finding.files.slice(0, 8).map((file) => {
                const url = fileUrl(github, commit, file);
                return url ? (
                  <a key={file} href={url} target="_blank" rel="noreferrer" className="font-mono text-[13px] no-underline hover:underline" title={file}>
                    {fileLabel(file, finding.files)}
                  </a>
                ) : (
                  <span key={file} className="font-mono text-[13px]" title={file}>
                    {fileLabel(file, finding.files)}
                  </span>
                );
              })}
              {finding.files.length > 8 ? <span className="text-[13px] text-faint">+{finding.files.length - 8}</span> : null}
            </Def>
          ) : null}
        </dl>
      ) : null}
      <DataTable
        columns={measureColumns}
        rows={measureList}
        rowKey={(row) => row.key}
        empty={finding.detailOmitted ? "The measured values of this finding are not in the export." : "The candidate carries no measured value."}
      />
      <div className="flex flex-col gap-3 border-t px-5 py-4">
        {Object.keys(details).length > 0 ? (
          <Fold summary="What the detector also recorded">
            <PayloadView repo={repo} value={details} notes={index} />
          </Fold>
        ) : null}
        {metrics.length > 0 ? (
          <Fold summary="Metric notes behind it" count={metrics.length} contentClassName="-mx-5">
            <DataTable columns={metricColumns} rows={metrics} rowKey={(row) => row.id} />
          </Fold>
        ) : (
          <p className="text-xs text-muted-foreground">
            {finding.detailOmitted ? "The links of this finding to its metric notes are not in the export." : "No metric note is linked to this finding."}
          </p>
        )}
      </div>
    </Panel>
  );

  const codePanel = (
    <Panel
      title="Code"
      description={spans.length > 0 ? `${plural(spans.length, "excerpt", "excerpts")} in ${plural(spanFiles.length, "file", "files")}` : undefined}
      info="Excerpts as stored on the board, in the order the detector weighs its places. Long lists keep their tail folded."
    >
      {foldedSpans > 0 ? (
        <ol className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(min(100%,340px),1fr))] gap-x-6 gap-y-1 rounded-lg bg-muted px-4 py-3 text-[13px]" aria-label="All places of this finding">
          {spanFiles.map((group) => (
            <li key={group.path} className="flex min-w-0 flex-wrap items-baseline gap-x-2.5">
              <span className="font-mono [overflow-wrap:anywhere]" title={group.path}>
                {fileLabel(
                  group.path,
                  spanFiles.map((entry) => entry.path),
                )}
              </span>
              <span className="inline-flex flex-wrap gap-x-2">
                {group.spans.map((note) => {
                  const url = text(note.payload.url) || githubUrl(github, note.locator);
                  const lines = lineRange(Number(note.payload.start ?? note.locator?.start ?? 0), Number(note.payload.end ?? note.locator?.end ?? 0));
                  return url ? (
                    <a key={note.id} href={url} target="_blank" rel="noreferrer" className="font-mono text-xs no-underline hover:underline" title={text(note.payload.role) || undefined}>
                      {lines}
                    </a>
                  ) : (
                    <span key={note.id} className="font-mono text-xs text-muted-foreground">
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
        <section key={group.path} className="flex min-w-0 flex-col gap-4 [&+&]:mt-2 [&+&]:border-t [&+&]:pt-4">
          {spanFiles.length > 1 || group.folded.length > 0 ? fileHead(group.path, group.open.length + group.folded.length) : null}
          {group.open.map(excerpt)}
          {group.folded.length > 0 ? (
            <Fold summary={`Show ${plural(group.folded.length, "more excerpt", "more excerpts")} of this file`} contentClassName="gap-4">
              {group.folded.map(excerpt)}
            </Fold>
          ) : null}
        </section>
      ))}
      {foldedFiles.length > 0 ? (
        <Fold
          summary={`Show ${plural(
            foldedFiles.reduce((sum, group) => sum + group.spans.length, 0),
            "more excerpt",
            "more excerpts",
          )} in ${plural(foldedFiles.length, "more file", "more files")}`}
          contentClassName="gap-6"
        >
          {foldedFiles.map((group) => (
            <section key={group.path} className="flex min-w-0 flex-col gap-4">
              {fileHead(group.path, group.spans.length)}
              {group.spans.map(excerpt)}
            </section>
          ))}
        </Fold>
      ) : null}
      {observations.length > 0 ? (
        <div className="flex flex-col gap-1.5">
          <SubTitle>Reported places</SubTitle>
          {placeList(
            observations.map((note) => ({
              key: note.id,
              label: note.locator?.path ? `${note.locator.path}${note.locator.start != null ? ` ${lineRange(note.locator.start, note.locator.end)}` : ""}` : note.kind,
              url: githubUrl(github, note.locator),
              extra: (
                <NoteLink repo={repo} id={note.id} className="text-[13px]">
                  {note.summary || note.id}
                </NoteLink>
              ),
            })),
          )}
        </div>
      ) : null}
      {bareLocations.length > 0 ? (
        <div className="flex flex-col gap-1.5">
          <SubTitle>Places without an excerpt on the board</SubTitle>
          {placeList(
            bareLocations.map((location) => ({
              key: `${location.path}:${location.start}`,
              label: `${location.path} ${lineRange(location.start, location.end)}`,
              url: github && commit ? githubUrl(github, { commit, path: location.path, start: location.start, end: location.end }) : null,
              extra: location.role ? <span className="text-xs text-muted-foreground">{location.role}</span> : null,
            })),
          )}
        </div>
      ) : null}
    </Panel>
  );

  const graphPanel = hasGraph ? (
    <Panel
      title="Graph"
      description={`${plural(involved.length, "module", "modules")}, ${plural(moduleEdges.length, "edge", "edges")} named by the finding`}
      actions={
        <Button asChild variant="outline" size="sm">
          <AppLink href={mapHref(repo, { snapshot: snapshot?.label, highlight: involved })}>Show in the map</AppLink>
        </Button>
      }
    >
      <MiniGraph repo={repo} graph={graph} modules={involved} highlight={moduleEdges.map((entry) => entry.selector)} snapshot={snapshot?.label} />
      {moduleEdges.length > 0 ? (
        <div className="flex flex-col gap-1">
          <SubTitle>Edges named by the finding</SubTitle>
          <ul className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(280px,1fr))] gap-x-8 p-0">{moduleEdges.slice(0, OPEN_EDGES).map(edgeRow)}</ul>
        </div>
      ) : null}
      {moduleEdges.length > OPEN_EDGES ? (
        <Fold summary={`Show ${plural(moduleEdges.length - OPEN_EDGES, "more edge", "more edges")}`}>
          <ul className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(280px,1fr))] gap-x-8 p-0">{moduleEdges.slice(OPEN_EDGES).map(edgeRow)}</ul>
        </Fold>
      ) : null}
      <p className="text-xs text-muted-foreground">
        Source:{" "}
        <NoteLink repo={repo} id={graph.note.id}>
          {graph.note.summary || graph.note.id}
        </NoteLink>
      </p>
      {otherSelectors.length > 0 ? (
        <p className="text-xs text-muted-foreground">
          Selectors that are no module edge of this graph:{" "}
          {otherSelectors.map((entry) => (
            <code key={entry.selector} className="mr-2 text-xs">
              {entry.selector}
            </code>
          ))}
        </p>
      ) : null}
    </Panel>
  ) : null;

  const interpretationPanel = (
    <Panel
      title="What the models say"
      info="Written by models and checked against the evidence by the write gate. Not part of the rank: no model takes part in the score or the order."
    >
      <Judgment repo={repo} finding={finding} notes={index} />
      {triage ? (
        <ModelBlock source="dm" label="Pre-sorting" model={text(triage.payload.model) || null}>
          <dl className="m-0 flex flex-wrap gap-x-7 gap-y-1">
            {[
              ["Plausible", numberText(triage.payload.plausible)],
              ["Severity", numberText(triage.payload.severity_score)],
              ["Confidence of the severity", numberText(triage.payload.severity_confidence)],
            ].map(([label, value]) => (
              <div key={label} className="flex items-baseline gap-2">
                <dt className="text-[13px] text-muted-foreground">{label}</dt>
                <dd className="m-0 font-mono text-[13px] tabular-nums">{value}</dd>
              </div>
            ))}
            <div className="flex items-baseline gap-2">
              <dt className="text-[13px] text-muted-foreground">Note</dt>
              <dd className="m-0">
                <NoteLink repo={repo} id={triage.id} />
              </dd>
            </div>
          </dl>
        </ModelBlock>
      ) : (
        <p className="text-xs text-muted-foreground">No pre-sorting by the decision model for this finding.</p>
      )}
      {!finding.judgment && !finding.rejectedJudgment && refused > 0 ? (
        <p className="text-xs text-muted-foreground">
          The write gate refused {refused} {refused === 1 ? "judgment" : "judgments"} of this snapshot. The export does not say which findings they were about.{" "}
          <AppLink href={`/${repo}/runs`}>Runs and cost</AppLink>
        </p>
      ) : null}
    </Panel>
  );

  const relatedPanel =
    relatedList.length > 0 ? (
      <Panel title="Related" description="Decisions, rules, drift and changes tied to this finding">
        <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,380px),1fr))] items-start gap-3">
          {relatedList.map((entry) => (
            <NoteCard
              key={entry.note.id}
              repo={repo}
              note={entry.note}
              thinkerType={types[entry.note.thinker]}
              lead={entry.ties.map((item) => (
                <span key={`${item.direction}:${item.label}:${item.via}`} className="inline-flex items-center gap-1.5">
                  <span>{item.direction === "out" ? item.via : "this note"}</span>
                  {item.strong ? <Chip tone="danger">{item.label}</Chip> : <span className="font-medium text-foreground">{item.label}</span>}
                  <span>{item.direction === "out" ? "this note" : item.via}</span>
                </span>
              ))}
            />
          ))}
        </div>
      </Panel>
    ) : null;

  const tabs: HashTab[] = [
    {
      value: "overview",
      label: "Overview",
      content: (
        <PageGrid>
          {statementPanel}
          {measurementPanel}
          {orderedReviews.length > 0 ? (
            <PullRequests
              repo={repo}
              github={github}
              reviews={orderedReviews}
              total={finding.detector === "thin_review" && typeof finding.measures.thin_pull_requests === "number" ? finding.measures.thin_pull_requests : null}
              module={finding.detector === "thin_review" ? finding.modules[0] : undefined}
              trendHref={trendHref}
            />
          ) : null}
        </PageGrid>
      ),
    },
  ];
  if (hasCode) tabs.push({ value: "code", label: "Code", count: spans.length + bareLocations.length + observations.length, content: codePanel });
  if (graphPanel) tabs.push({ value: "graph", label: "Graph", content: graphPanel });
  tabs.push({ value: "interpretation", label: "Interpretation", content: interpretationPanel });
  if (relatedPanel) tabs.push({ value: "related", label: "Related", count: relatedList.length, content: relatedPanel });
  tabs.push({
    value: "trace",
    label: "Trace",
    count: sources.size + dependents.size,
    content: (
      <Panel title="Trace" info="How the finding was built: derived_from and evidence relations, level by level down to the observations on E0, and what was built on it.">
        <TraceChain repo={repo} note={anchor} sources={sources} dependents={dependents} thinkerTypes={types} github={github} />
      </Panel>
    ),
  });

  return (
    <div className="flex min-w-0 flex-col gap-5">
      <PageHeader
        className="md:flex-nowrap md:items-center"
        breadcrumb={
          <Breadcrumb>
            <BreadcrumbList>
              <BreadcrumbItem>
                <BreadcrumbLink asChild>
                  <AppLink href={listHref}>Findings</AppLink>
                </BreadcrumbLink>
              </BreadcrumbItem>
              <BreadcrumbSeparator />
              <BreadcrumbItem>
                <BreadcrumbPage>{finding.rank !== null && !finding.notAnalysed ? `Rank ${finding.rank}` : "This finding"}</BreadcrumbPage>
              </BreadcrumbItem>
            </BreadcrumbList>
          </Breadcrumb>
        }
        title={finding.title}
        description={
          <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
            {finding.detector ? (
              <span>
                Detector <span className="font-mono text-[13px] text-foreground">{finding.detector}</span>
              </span>
            ) : null}
            {finding.category ? (
              <>
                <Dot />
                <span>{finding.category.replace(/_/g, " ")}</span>
              </>
            ) : null}
            <Dot />
            <span className="font-medium text-foreground">{rankText}</span>
            {verdictChip(finding)}
          </span>
        }
        meta={
          <span className="flex min-w-0 max-w-full flex-wrap items-center gap-x-1.5 gap-y-1 font-mono text-faint">
            {finding.ranked ? (
              <span>
                ranked <NoteLink repo={repo} id={finding.ranked.id} className="text-faint hover:text-primary" />
              </span>
            ) : null}
            {finding.candidate ? (
              <>
                {finding.ranked ? <Dot /> : null}
                <span>
                  candidate <NoteLink repo={repo} id={finding.candidate.id} className="text-faint hover:text-primary" />
                </span>
              </>
            ) : finding.detailOmitted ? (
              <>
                {finding.ranked ? <Dot /> : null}
                <span>
                  candidate <NoteLink repo={repo} id={finding.detailOmitted.id} className="text-faint hover:text-primary" />, without detail in the export
                </span>
              </>
            ) : null}
            {snapshot ? (
              <>
                <Dot />
                <span>snapshot {snapshot.label}</span>
              </>
            ) : null}
          </span>
        }
        actions={
          <div className="flex items-center gap-4">
            <Triage repo={repo} finding={finding} github={github} />
            {finding.score !== null && !finding.notAnalysed ? <ScoreCard score={finding.score} /> : null}
          </div>
        }
      />

      {finding.notAnalysed ? (
        <Alert variant="warning">
          <TriangleAlert />
          <AlertTitle>Not analysed</AlertTitle>
          <AlertDescription>
            A source was missing, so nothing was analysed. This is not a statement about the code, and it does not mean that there is no problem.
          </AlertDescription>
        </Alert>
      ) : null}
      {finding.detailOmitted ? (
        <Alert variant="info">
          <AlertDescription>
            The export holds no measures, places and code for this finding of an earlier snapshot. They are on the board. Rank, score and factors are complete.
          </AlertDescription>
        </Alert>
      ) : null}

      <HashTabs label="Sections of this finding" defaultValue="overview" tabs={tabs} />
    </div>
  );
}
