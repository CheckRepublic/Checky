import { NoteLink } from "@/components/NoteLink";
import { joinClauses } from "@/lib/chartSummary";
import type { DiffScope } from "@/lib/diffGraph";
import { buildDiffGraph, listAllPairs, listPairs, pickPair } from "@/lib/drift";

import { DiffGraphCanvas } from "./DiffGraphCanvas";

interface DiffGraphProps {
  repo: string;
  /** Label of the pair of snapshots. Default: the pair that ends at head. */
  pair?: string;
  /** Frame named by a saved answer. */
  frame?: string;
  /** "all": every module. "changes": only modules that a change touches. Default: by the size of the graph. */
  scope?: DiffScope;
  /** Name of the search param that switches the scope. Without it the switch is not shown. */
  scopeParam?: string;
  /** Also resolve `pair` among the light steps between neighbouring snapshots, not only the key pairs. */
  withLight?: boolean;
}

/**
 * The module graph of the later snapshot with what changed since the earlier one.
 * The server computes the model from module edges and drift items; the browser only draws it.
 */
export async function DiffGraph({ repo, pair, frame, scope, scopeParam, withLight = false }: DiffGraphProps) {
  const pairs = await (withLight ? listAllPairs(repo) : listPairs(repo));
  const chosen = frame ? pairs.find((entry) => entry.frame === frame) : pickPair(pairs, pair);
  if (!chosen) {
    return <p className="rounded-lg bg-muted px-4 py-3 text-[13px] text-muted-foreground">{frame ? "The graph of the recorded pair is no longer in the export." : "The export holds no pair of snapshots, so there is nothing to compare."}</p>;
  }

  const model = await buildDiffGraph(repo, chosen, scope);
  if (!model || model.totals.modules === 0) {
    return <p className="rounded-lg bg-muted px-4 py-3 text-[13px] text-muted-foreground">The export holds neither a dependency graph nor a drift item for the pair {chosen.label}.</p>;
  }

  // What Checky reads of the picture: the largest change of an edge, the counts of the whole graph, new cycles.
  const largest = model.edges.filter((edge) => edge.status !== "same").sort((a, b) => b.size - a.size)[0];
  const cycled = model.edges.filter((edge) => edge.inNewCycle).length;
  const { totals } = model;
  const data = joinClauses([
    largest ? `largest change: ${largest.source} uses ${largest.target}, ${largest.before ?? 0} to ${largest.after ?? 0} references (${largest.status})` : "no dependency changed",
    `from ${model.pair.fromLabel} to ${model.pair.toLabel}: ${totals.added} new, ${totals.removed} removed, ${totals.changed} changed, ${totals.retargeted} retargeted, ${totals.same} the same, ${totals.modules} modules`,
    cycled > 0 ? `${cycled} ${cycled === 1 ? "edge" : "edges"} in a new cycle` : "",
  ]);

  return (
    <div className="flex min-w-0 flex-col gap-2" data-checky-data={data}>
      {!frame && pair && pair !== chosen.label ? (
        <p className="text-xs text-muted-foreground">
          The pair {pair} is not in the export. This is {chosen.label}.
        </p>
      ) : null}
      <DiffGraphCanvas repo={repo} model={model} scopeParam={scopeParam} />
      <p className="text-xs text-muted-foreground">
        {model.basis === "graphs" ? (
          <>
            Compared:{" "}
            {model.graphNotes.before ? (
              <NoteLink repo={repo} id={model.graphNotes.before}>
                dependency graph of {model.pair.fromLabel}
              </NoteLink>
            ) : null}{" "}
            and{" "}
            {model.graphNotes.after ? (
              <NoteLink repo={repo} id={model.graphNotes.after}>
                dependency graph of {model.pair.toLabel}
              </NoteLink>
            ) : null}
            .
          </>
        ) : model.basis === "later_graph" && model.graphNotes.after ? (
          <>
            The export holds no graph of {model.pair.fromLabel}. Changes are taken from the drift items and drawn on the{" "}
            <NoteLink repo={repo} id={model.graphNotes.after}>
              dependency graph of {model.pair.toLabel}
            </NoteLink>
            .
          </>
        ) : (
          <>The export holds no dependency graph for this pair. The picture shows the modules and edges named by the drift items.</>
        )}
      </p>
    </div>
  );
}
