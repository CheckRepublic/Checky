import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { NoteLink } from "@/components/NoteLink";
import { Panel, type PanelSpan } from "@/components/Panel";
import { RESULT_LINK } from "@/components/ResultCard";
import { subTitle } from "@/components/type";
import { getManifest, getNotes } from "@/lib/board";
import { joinClauses, topList } from "@/lib/chartSummary";
import { toItem, type DriftItem } from "@/lib/drift";
import { getFindings, type Finding } from "@/lib/findings";
import { formatInt } from "@/lib/format";
import { edgeKey, getModuleGraph } from "@/lib/graph";
import { findingHref, findingsHref } from "@/lib/links";
import { num, str } from "@/lib/payload";
import { withParams } from "@/lib/snapshots";
import { comparisonPhrase, type Facts } from "@/lib/today";
import { cn } from "@/lib/utils";

import { MAP_ANCHOR } from "./EngineerMap";
import { UsesMatrixGrid, type MatrixCell } from "./UsesMatrixGrid";

// "Dependency matrix": the references between the largest modules of the newest snapshot as a square matrix.
// A row module uses a column module. The modules are sorted from stable to unstable (module.instability),
// so a dependency below the diagonal points at more stable code and one above it at less stable code.

/** Modules in the matrix: the largest by lines of code. With more, a laptop could not show the matrix whole. */
const LARGEST = 14;
/** Steps of the tint of a cell. */
const STEPS = 5;
/** Rows of one group of "Notable dependencies". The rest is one line with a link. */
const SHOWN = 5;

/**
 * The tint of a cell, 1 to 5, on a logarithmic scale up to the strongest cell. A few pairs hold most of the
 * references, so equal steps would leave nearly every other cell in the lightest tint.
 */
function stepOf(weight: number, strongest: number): number {
  if (weight <= 0) return 0;
  if (strongest <= 1) return STEPS;
  return Math.min(STEPS, Math.max(1, Math.ceil((STEPS * Math.log(1 + weight)) / Math.log(1 + strongest))));
}

const references = (count: number): string => `${formatInt(count)} ${count === 1 ? "reference" : "references"}`;

/** The frames of the marked cells, also drawn in the legend and in the list next to the matrix. */
const MARK = "inline-block size-4 shrink-0 rounded-sm outline-2 -outline-offset-2";
const MARK_NEW = cn(MARK, "outline-dashed outline-warning-strong");
const MARK_UNSTABLE = cn(MARK, "outline-solid outline-destructive");
const LEGEND_TINT = ["bg-chart-1/10", "bg-chart-1/25", "bg-chart-1/45", "bg-chart-1/70", "bg-chart-1"];

function Group({ mark, title, children }: { mark: string; title: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-2 border-t border-border pt-3 first:border-t-0 first:pt-0">
      <h4 className={cn(subTitle, "flex items-center gap-2")}>
        <span className={mark} aria-hidden="true" />
        {title}
      </h4>
      {children}
    </div>
  );
}

function Row({ text, href, link }: { text: string; href: string; link: string }) {
  return (
    <li className="flex flex-col items-start gap-0.5">
      <span className="[overflow-wrap:anywhere]">{text}</span>
      <AppLink href={href} className={RESULT_LINK}>
        {link}
      </AppLink>
    </li>
  );
}

interface UsesMatrixProps {
  repo: string;
  /** The facts of the chosen comparison: its pair decides which dependencies are new. */
  facts: Facts;
  /** The module the reader chose. It joins the matrix when it is not among the largest modules. */
  module?: string;
  /** Controls at the right end of the header: the module picker and the switch between the map and the matrix. */
  actions?: ReactNode;
  span?: PanelSpan;
}

/**
 * The matrix of the Engineer page. It stands in the place of the module map (EngineerMap), so it carries the
 * same id and target name. Every number is read from the module graph, the drift items and the ranked findings.
 */
export async function UsesMatrix({ repo, facts, module = "", actions, span = 12 }: UsesMatrixProps) {
  const [manifest, graph, metrics, drift, findings] = await Promise.all([
    getManifest(repo),
    getModuleGraph(repo),
    getNotes(repo, "metric.value"),
    getNotes(repo, "drift.item"),
    getFindings(repo),
  ]);
  if (!graph || graph.modules.length === 0) {
    return (
      <Panel id={MAP_ANCHOR} data-checky-target="map" title="Dependency matrix" className="scroll-mt-4" actions={actions} span={span}>
        <p className="text-sm text-muted-foreground">The export holds no dependency graph of the newest snapshot, so there is no matrix.</p>
      </Panel>
    );
  }

  const instability = new Map<string, number>();
  for (const note of metrics) {
    if (note.frame !== graph.snapshot?.frame || note.payload.metric !== "module.instability") continue;
    const name = note.subject.find((subject) => subject.type === "module")?.ref;
    const value = num(note.payload.value);
    if (name && value !== null) instability.set(name, value);
  }

  const largest = [...graph.modules]
    .sort((a, b) => b.loc - a.loc || a.name.localeCompare(b.name))
    .slice(0, LARGEST)
    .map((entry) => entry.name);
  const chosen = graph.byName.has(module) ? module : "";
  const added = chosen !== "" && !largest.includes(chosen);
  // Instability lies between 0 and 1. A module without the measure goes to the end.
  const place = (name: string) => instability.get(name) ?? 2;
  const names = (added ? [...largest, chosen] : largest).sort((a, b) => place(a) - place(b) || a.localeCompare(b));
  const inside = new Set(names);

  const phrase = comparisonPhrase(facts);
  const since = phrase.startsWith("since") ? phrase : `in ${phrase}`;
  const pair = manifest?.all_pairs.find((entry) => entry.frame === facts.note.frame)?.label;
  const driftHref = withParams(`/${repo}/drift`, { pair, show: "usages" });

  // New in the chosen comparison: the drift items "new usage" of its pair.
  const fresh = drift.filter((note) => note.frame === facts.note.frame && note.payload.type === "new_usage").map(toItem);
  const ends = (item: DriftItem) => ({ src: str(item.measures.src), dst: str(item.measures.dst) });
  const freshByKey = new Map(fresh.map((item) => [edgeKey(ends(item).src, ends(item).dst), item]));
  // Ranked by the detector unstable_dependency: the module and the least stable module it depends on.
  const unstable = findings.ranked.filter((finding) => finding.detector === "unstable_dependency" && finding.modules.length >= 2);
  const unstableByKey = new Map(unstable.map((finding) => [edgeKey(finding.modules[0]!, finding.modules[1]!), finding]));

  const weightOf = (row: string, column: string) => graph.edgeByKey.get(edgeKey(row, column))?.weight ?? 0;
  const strongest = Math.max(0, ...names.flatMap((row) => names.map((column) => weightOf(row, column))));
  const stability = (from: string, to: string) => {
    const a = instability.get(from);
    const b = instability.get(to);
    return a === undefined || b === undefined ? "" : ` (instability ${a.toFixed(2)} → ${b.toFixed(2)})`;
  };

  const cells: MatrixCell[][] = names.map((row) =>
    names.map((column) => {
      const key = edgeKey(row, column);
      const weight = weightOf(row, column);
      const isNew = freshByKey.has(key);
      const finding = unstableByKey.get(key);
      const text =
        row === column
          ? ""
          : weight === 0
            ? `${row} does not use ${column}.`
            : [
                `${row} uses ${column}: ${references(weight)}.`,
                isNew ? `New ${since}.` : "",
                finding ? `${column} is less stable${stability(row, column)}.` : "",
              ]
                .filter(Boolean)
                .join(" ");
      return {
        weight,
        step: stepOf(weight, strongest),
        isNew,
        unstable: finding !== undefined,
        text,
        href: finding ? findingHref(repo, finding.id) : isNew ? driftHref : null,
        linkLabel: finding ? "Open the finding" : isNew ? "Open in Drift" : "",
      };
    }),
  );

  // What the list names: the marked cells of the matrix, the chosen module first. A new dependency of the
  // chosen module is named also when its other module is not in the matrix.
  const mine = (a: string, b: string) => (chosen !== "" && (a === chosen || b === chosen) ? 0 : 1);
  const freshListed = fresh
    .filter((item) => mine(ends(item).src, ends(item).dst) === 0 || (inside.has(ends(item).src) && inside.has(ends(item).dst)))
    .sort((a, b) => {
      const [x, y] = [ends(a), ends(b)];
      return mine(x.src, x.dst) - mine(y.src, y.dst) || weightOf(y.src, y.dst) - weightOf(x.src, x.dst) || x.src.localeCompare(y.src) || x.dst.localeCompare(y.dst);
    });
  const freshShown = freshListed.slice(0, SHOWN);
  const freshTotal = manifest?.drift_totals?.[facts.note.frame]?.new_usage ?? fresh.length;
  const freshRest = Math.max(0, freshTotal - freshShown.length);
  // The line under the list counts what the list does not name.
  const part = (count: number, text: string) => (count > 0 ? `${formatInt(count)} ${text}` : "");
  let freshMore: string[];
  if (chosen === "") {
    const between = freshListed.length - freshShown.length;
    freshMore = [part(between, "more between these modules"), part(freshRest - between, `${between > 0 ? "" : "more "}between other modules`)];
  } else if (freshTotal > fresh.length) {
    // The export keeps the 100 largest drift items of a type. With more, the page cannot tell which module the others touch.
    freshMore = [part(freshRest, "more in this comparison")];
  } else {
    const ofChosen = freshListed.slice(SHOWN).filter((item) => mine(ends(item).src, ends(item).dst) === 0).length;
    freshMore = [part(ofChosen, `more of ${chosen}`), part(freshRest - ofChosen, `more that do not touch ${chosen}`)];
  }
  const pointing = (finding: Finding) => ({ from: finding.modules[0]!, to: finding.modules[1]! });
  const unstableInside = unstable
    .filter((finding) => inside.has(pointing(finding).from) && inside.has(pointing(finding).to))
    .sort((a, b) => mine(pointing(a).from, pointing(a).to) - mine(pointing(b).from, pointing(b).to));
  const unstableElsewhere = unstable.length - unstableInside.length;

  // What Checky reads of the matrix: its strongest cells, how many pairs use each other, and the marked cells.
  const used = names.flatMap((row) => names.filter((column) => column !== row && weightOf(row, column) > 0).map((column) => ({ name: `${row} uses ${column}`, value: weightOf(row, column) })));
  const freshInside = fresh.filter((item) => inside.has(ends(item).src) && inside.has(ends(item).dst)).length;
  const data = joinClauses([
    used.length > 0 ? `heaviest use, in references: ${topList(used, 3)}` : "no module uses another",
    `${names.length} modules, ${used.length} pairs where one uses the other`,
    `${freshInside} new ${since}`,
    `${unstableInside.length} ranked as pointing at less stable code`,
  ]);

  const scope =
    names.length === graph.modules.length
      ? `All ${names.length} modules`
      : `The ${largest.length} largest modules by lines of code${added ? ` and ${chosen}` : ""}`;

  return (
    <Panel id={MAP_ANCHOR} data-checky-target="map" title="Dependency matrix" description="Row uses column" className="scroll-mt-4" actions={actions} span={span}>
      <div className="grid gap-x-8 gap-y-5 xl:grid-cols-[minmax(0,1fr)_minmax(240px,300px)]">
        <div className="flex min-w-0 flex-col gap-3" data-checky-data={data}>
          <p className="text-[13px] text-muted-foreground">
            {scope}, sorted from stable to unstable. A dependency below the diagonal points at more stable code, one above it at less stable code.
          </p>

          <UsesMatrixGrid names={names} cells={cells} chosen={chosen} />

          <ul className="flex list-none flex-wrap items-center gap-x-5 gap-y-2 p-0 text-xs text-muted-foreground" aria-label="Legend">
            <li className="flex items-center gap-1.5">
              fewer
              <span className="flex gap-px" aria-hidden="true">
                {LEGEND_TINT.map((tint) => (
                  <span key={tint} className={cn("size-2.5 rounded-sm", tint)} />
                ))}
              </span>
              more references, with the number in the strongest cells
            </li>
            <li className="flex items-center gap-1.5">
              <span className={MARK_NEW} aria-hidden="true" />
              new {since}
            </li>
            <li className="flex items-center gap-1.5">
              <span className={MARK_UNSTABLE} aria-hidden="true" />
              ranked: points at less stable code
            </li>
          </ul>

          <p className="text-xs text-muted-foreground">
            Source: <NoteLink repo={repo} id={graph.note.id}>{graph.note.summary || graph.note.id}</NoteLink>
          </p>
        </div>

        <section aria-label="Notable dependencies" className="flex min-w-0 flex-col gap-3 text-[13px] max-xl:border-t max-xl:border-border max-xl:pt-4 xl:border-l xl:border-border xl:pl-6">
          <h3 className={subTitle}>Notable dependencies</h3>

          <Group mark={MARK_NEW} title={`New ${since}`}>
            {freshShown.length > 0 ? (
              <ul className="flex list-none flex-col gap-2.5 p-0">
                {freshShown.map((item) => (
                  <Row key={item.note.id} text={item.sentence} href={driftHref} link="Open in Drift" />
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted-foreground">No new dependency between these modules.</p>
            )}
            {freshMore.some(Boolean) ? (
              <AppLink href={driftHref} className={RESULT_LINK}>
                {freshMore.filter(Boolean).join(", ")}
              </AppLink>
            ) : null}
          </Group>

          <Group mark={MARK_UNSTABLE} title="Points at less stable code">
            {unstableInside.length > 0 ? (
              <ul className="flex list-none flex-col gap-2.5 p-0">
                {unstableInside.slice(0, SHOWN).map((finding) => {
                  const { from, to } = pointing(finding);
                  return (
                    <Row
                      key={finding.id}
                      text={`${from} depends on ${to}, which is less stable${stability(from, to)}.${finding.rank !== null ? ` Rank ${finding.rank} of the findings.` : ""}`}
                      href={findingHref(repo, finding.id)}
                      link="Open the finding"
                    />
                  );
                })}
              </ul>
            ) : (
              <p className="text-sm text-muted-foreground">No ranked finding of this kind between these modules.</p>
            )}
            {unstableInside.length > SHOWN || unstableElsewhere > 0 ? (
              <AppLink href={findingsHref(repo, { detector: "unstable_dependency" })} className={RESULT_LINK}>
                {[
                  unstableInside.length > SHOWN ? `${formatInt(unstableInside.length - SHOWN)} more between these modules` : "",
                  unstableElsewhere > 0 ? `${formatInt(unstableElsewhere)} ${unstableInside.length > SHOWN ? "" : "more "}with a module outside the matrix` : "",
                ]
                  .filter(Boolean)
                  .join(", ")}
              </AppLink>
            ) : null}
          </Group>
        </section>
      </div>
    </Panel>
  );
}
