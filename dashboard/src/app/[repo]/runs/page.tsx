import type { Metadata } from "next";

import { DataTable, type Column } from "@/components/DataTable";
import { EmptyState } from "@/components/EmptyState";
import { KindChip } from "@/components/KindChip";
import { ModelUsePanel } from "@/components/ModelUsePanel";
import { PageGrid } from "@/components/PageGrid";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { ShareBar } from "@/components/ShareBar";
import { ThinkerChip } from "@/components/ThinkerChip";
import { Tiles } from "@/components/Tiles";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Alert } from "@/components/ui/alert";
import { ToneBadge } from "@/components/views/ToneBadge";
import { getManifest, listRepos } from "@/lib/board";
import { idleReason } from "@/lib/idle";
import { formatCost, formatDateTime, formatInt, formatPercent, shortFrameKey } from "@/lib/format";
import type { Run, ThinkerType } from "@/lib/types";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Runs and cost" };

interface Sum {
  runs: number;
  notes: number;
  rejected: number;
  input: number;
  output: number;
  cost: number;
}

interface ThinkerRow extends Sum {
  thinker: string;
  type: ThinkerType;
  version: string;
  list: Run[];
  /** Runs to check: they did not end with the status "done", or they carry a remark in the error field. */
  trouble: number;
}

interface ModelRow extends Sum {
  model: string;
}

const emptySum = (): Sum => ({ runs: 0, notes: 0, rejected: 0, input: 0, output: 0, cost: 0 });

/**
 * Runs, tokens and cost count every run: they are work that was done and money that was spent.
 * Notes count current runs only. A replaced run wrote notes that are no longer current, or that
 * the later run carried over and counts again.
 */
function add(sum: Sum, run: Run): void {
  sum.runs += 1;
  sum.input += run.input_tokens;
  sum.output += run.output_tokens;
  sum.cost += run.cost_usd;
  if (run.current) {
    sum.notes += run.notes;
    sum.rejected += run.rejected;
  }
}

const inTrouble = (run: Run): boolean => run.error !== null || run.status !== "done";

/** Cost bar with its share in percent. */
function Share({ value, total, type }: { value: number; total: number; type?: ThinkerType }) {
  const share = total > 0 ? value / total : 0;
  return (
    <span className="inline-flex min-w-28 items-center gap-2">
      <ShareBar share={share} type={type} />
      <span className="w-[4ch] text-right text-xs text-muted-foreground tabular-nums">{formatPercent(share)}</span>
    </span>
  );
}

const faint = (text: string) => <span className="text-faint">{text}</span>;

/** Column layout of the thinker table. Header, rows and total share it so the figures line up. */
const THINKER_GRID = "grid min-w-[980px] grid-cols-[minmax(190px,1.6fr)_56px_72px_72px_104px_104px_88px_minmax(140px,1fr)_20px] items-center gap-x-3 px-5";
const NUM = "text-right tabular-nums whitespace-nowrap";

function RunStatus({ run }: { run: Run }) {
  const tone = run.error !== null ? "red" : run.status !== "done" ? "warn" : "muted";
  return (
    <span className="flex flex-col items-start gap-0.5 text-xs">
      <ToneBadge tone={tone} className="text-xs">
        {run.status || "unknown"}
      </ToneBadge>
      {run.current ? null : <span className="text-faint">replaced by a later run</span>}
      {run.error ? <span className="max-w-[44ch] text-destructive [overflow-wrap:anywhere]">{run.error}</span> : null}
    </span>
  );
}

export default async function RunsPage(props: PageProps<"/[repo]/runs">) {
  const { repo } = await props.params;
  const manifest = await getManifest(repo);

  if (!manifest || manifest.runs.length === 0) {
    const known = manifest ? undefined : (await listRepos()).find((entry) => entry.name === repo);
    return (
      <PageGrid>
        <PageHeader title="Runs and cost" description={manifest?.display_name ?? known?.display_name ?? repo} />
        <EmptyState title="No run recorded yet" command="checky run">
          <p>After a run, this page lists every thinker with its tokens and its cost.</p>
        </EmptyState>
      </PageGrid>
    );
  }

  const total = emptySum();
  const byThinker = new Map<string, ThinkerRow>();
  const byModel = new Map<string, ModelRow>();
  const notesByType: Record<ThinkerType, number> = { deterministic: 0, decision_model: 0, llm: 0, feeder: 0 };

  for (const run of manifest.runs) {
    add(total, run);
    let thinker = byThinker.get(run.thinker);
    if (!thinker) {
      thinker = { thinker: run.thinker, type: run.type, version: run.version, list: [], trouble: 0, ...emptySum() };
      byThinker.set(run.thinker, thinker);
    }
    add(thinker, run);
    thinker.list.push(run);
    if (inTrouble(run)) thinker.trouble += 1;
    if (run.model) {
      let model = byModel.get(run.model);
      if (!model) {
        model = { model: run.model, ...emptySum() };
        byModel.set(run.model, model);
      }
      add(model, run);
    }
    if (run.current && run.type in notesByType) notesByType[run.type] += run.notes;
  }

  const thinkers = [...byThinker.values()].sort((a, b) => b.cost - a.cost || b.input + b.output - (a.input + a.output) || a.thinker.localeCompare(b.thinker));
  const models = [...byModel.values()].sort((a, b) => b.cost - a.cost || a.model.localeCompare(b.model));
  const withoutModel = notesByType.deterministic + notesByType.feeder;
  const failed = manifest.runs.filter(inTrouble).length;
  const replaced = manifest.runs.filter((run) => !run.current).length;
  const usage = manifest.usage;
  const analysis = manifest.usage_analysis;
  const differs = Math.abs(usage.cost_usd - total.cost) > 0.00005 || usage.input_tokens !== total.input || usage.output_tokens !== total.output;
  // What the analysis on screen cost is the headline. Everything ever spent on the board stands next to it.
  const shown = analysis ?? { cost_usd: usage.cost_usd, input_tokens: usage.input_tokens, output_tokens: usage.output_tokens, runs: total.runs };
  const extra = analysis !== null && (Math.abs(usage.cost_usd - analysis.cost_usd) > 0.00005 || usage.input_tokens !== analysis.input_tokens || usage.output_tokens !== analysis.output_tokens);

  // A light frame is a quarter start or a step between two of them: it carries metrics and drift only.
  const light = new Set([...manifest.all_snapshots, ...manifest.all_pairs].filter((frame) => frame.key === false).map((frame) => frame.frame));
  const lightRuns = manifest.runs.filter((run) => light.has(run.frame_key)).length;
  // The order of the frames in the manifest: the repo first, then snapshots by date, then pairs.
  const frameOrder = new Map(["repo", ...manifest.all_snapshots.map((frame) => frame.frame), ...manifest.all_pairs.map((frame) => frame.frame)].map((key, position) => [key, position]));
  const byFrame = (a: Run, b: Run): number =>
    (frameOrder.get(a.frame_key) ?? Number.MAX_SAFE_INTEGER) - (frameOrder.get(b.frame_key) ?? Number.MAX_SAFE_INTEGER) || Number(b.current) - Number(a.current);

  const modelColumns: Column<ModelRow>[] = [
    { id: "model", header: "Model", nowrap: true, cell: (row) => <span className="font-mono">{row.model}</span> },
    { id: "runs", header: "Runs", numeric: true, cell: (row) => formatInt(row.runs) },
    { id: "input", header: "Input tokens", numeric: true, cell: (row) => formatInt(row.input) },
    { id: "output", header: "Output tokens", numeric: true, cell: (row) => formatInt(row.output) },
    { id: "cost", header: "Cost", numeric: true, cell: (row) => formatCost(row.cost) },
    { id: "share", header: "Share of cost", cell: (row) => (total.cost > 0 ? <Share value={row.cost} total={total.cost} /> : faint("no cost recorded")) },
  ];

  const runColumns: Column<Run>[] = [
    {
      id: "frame",
      header: "Frame",
      nowrap: true,
      cell: (run) => {
        // two rows can share a label, for example "head" before and after a new commit
        const key = shortFrameKey(run.frame_key);
        return (
          <span className="font-mono" title={run.frame_key || undefined}>
            {run.frame}
            {key ? <span className="text-faint"> {key}</span> : null}
          </span>
        );
      },
    },
    {
      id: "detail",
      header: "Detail",
      nowrap: true,
      cell: (run) => (run.frame_key === "repo" ? faint("whole repository") : light.has(run.frame_key) ? faint("metrics only") : "full"),
    },
    {
      id: "status",
      header: "Status",
      cell: (run) => <RunStatus run={run} />,
    },
    { id: "version", header: "Version", nowrap: true, cell: (run) => <span className="text-muted-foreground tabular-nums">{run.version}</span> },
    { id: "model", header: "Model", nowrap: true, cell: (run) => (run.model ? <span className="font-mono">{run.model}</span> : faint("none")) },
    { id: "input", header: "Input tokens", numeric: true, cell: (run) => formatInt(run.input_tokens) },
    { id: "output", header: "Output tokens", numeric: true, cell: (run) => formatInt(run.output_tokens) },
    { id: "cost", header: "Cost", numeric: true, cell: (run) => formatCost(run.cost_usd) },
    { id: "notes", header: "Notes", numeric: true, cell: (run) => formatInt(run.notes) },
    { id: "rejected", header: "Rejected", numeric: true, cell: (run) => formatInt(run.rejected) },
  ];

  const rowCells = (row: ThinkerRow) => (
    <>
      <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
        <ThinkerChip thinker={row.thinker} type={row.type} />
        {row.trouble > 0 ? <ToneBadge tone="red" className="text-xs">{row.trouble} to check</ToneBadge> : null}
      </span>
      <span className={NUM}>{formatInt(row.runs)}</span>
      <span className={NUM}>{formatInt(row.notes)}</span>
      <span className={NUM}>{formatInt(row.rejected)}</span>
      <span className={NUM}>{formatInt(row.input)}</span>
      <span className={NUM}>{formatInt(row.output)}</span>
      <span className={NUM}>{formatCost(row.cost)}</span>
      <span>
        {row.cost > 0 ? (
          <Share value={row.cost} total={total.cost} type={row.type} />
        ) : (
          faint(row.type === "llm" || row.type === "decision_model" ? "no cost recorded" : "no model call")
        )}
      </span>
    </>
  );

  return (
    <PageGrid>
      <PageHeader
        title="Runs and cost"
        description={`Token usage of the ${manifest.display_name} analysis.`}
        meta={manifest.generated_at ? <span>exported {formatDateTime(manifest.generated_at)}</span> : null}
      />

      <Tiles
        items={[
          {
            label: "Cost",
            value: formatCost(shown.cost_usd),
            hint: extra ? `${formatCost(usage.cost_usd)} on this board in all` : undefined,
            info: extra
              ? "Cost of the analysis shown here. The hint adds everything ever spent on this board."
              : analysis
                ? "Cost of the analysis shown here. Nothing else was spent on this board."
                : "Spent on this board, all runs.",
          },
          {
            label: "Input tokens",
            value: formatInt(shown.input_tokens),
            hint: extra ? `${formatInt(usage.input_tokens)} in all runs` : undefined,
          },
          {
            label: "Output tokens",
            value: formatInt(shown.output_tokens),
            hint: extra ? `${formatInt(usage.output_tokens)} in all runs` : undefined,
          },
          {
            label: "Runs",
            value: formatInt(total.runs),
            hint: `${byThinker.size} thinkers${failed > 0 ? `, ${failed} to check` : ""}${manifest.idle.length > 0 ? `, ${manifest.idle.length} with no input` : ""}`,
            info: `${lightRuns > 0 ? `${formatInt(lightRuns)} runs were on snapshots with metrics only. ` : ""}${replaced > 0 ? `${formatInt(replaced)} runs were replaced by a later run. ` : ""}A run to check did not end with the status done, or carries an error remark.`,
          },
          {
            label: "Notes written",
            value: formatInt(total.notes),
            hint: `${formatInt(total.rejected)} rejected`,
            info: `${formatPercent(total.notes > 0 ? withoutModel / total.notes : 0)} of the notes (${formatInt(withoutModel)}) cost no tokens: no model wrote them.${replaced > 0 ? " Only current runs count." : ""}`,
          },
        ]}
      />

      {differs ? (
        <Alert variant="warning">
          The totals in the manifest ({formatCost(usage.cost_usd)}, {formatInt(usage.input_tokens)} input and {formatInt(usage.output_tokens)} output tokens) differ
          from the sum of the runs below ({formatCost(total.cost)}, {formatInt(total.input)} and {formatInt(total.output)}).
        </Alert>
      ) : null}

      <ModelUsePanel sent={shown.input_tokens} source={manifest.head_source} thinkers={manifest.thinkers} order={thinkers.map((row) => row.thinker)} notes={total.notes} withoutModel={withoutModel} />

      <Panel
        title="Runs per thinker"
        description="sorted by cost"
        info={
          <>
            Open a thinker to see its runs. Thinkers with a run to check or a rejected note start open. Chip colour shows who wrote the notes: grey deterministic, amber LLM, dashed
            decision model. A light cost bar marks a decision model.{replaced > 0 ? " Notes count current runs only." : ""}
          </>
        }
        flush
      >
        <div className="overflow-x-auto text-[13px]">
          <div className={cn(THINKER_GRID, "h-10 border-b font-semibold whitespace-nowrap text-muted-foreground")}>
            <span>Thinker</span>
            <span className="text-right">Runs</span>
            <span className="text-right">Notes</span>
            <span className="text-right">Rejected</span>
            <span className="text-right">Input tokens</span>
            <span className="text-right">Output tokens</span>
            <span className="text-right">Cost</span>
            <span>Share of cost</span>
            <span aria-hidden="true" />
          </div>
          <Accordion type="multiple" defaultValue={thinkers.filter((row) => row.trouble > 0 || row.rejected > 0).map((row) => row.thinker)}>
            {thinkers.map((row) => (
              <AccordionItem key={row.thinker} value={row.thinker}>
                <AccordionTrigger className={cn(THINKER_GRID, "w-full rounded-none py-2 text-[13px] font-normal hover:bg-row-hover hover:text-foreground")}>{rowCells(row)}</AccordionTrigger>
                <AccordionContent>
                  <div className="bg-muted/50 py-2" id={`runs-${row.thinker}`}>
                    <DataTable columns={runColumns} rows={[...row.list].sort(byFrame)} rowKey={(run, index) => `${run.frame_key || run.frame}:${index}`} />
                    {row.list.some((run) => run.rejections.length > 0) ? (
                      <ul className="flex list-none flex-col gap-1.5 px-5 pt-3 pb-1 text-[13px]">
                        {row.list.flatMap((run, runIndex) =>
                          run.rejections.map((item, index) => (
                            <li key={`${runIndex}:${index}`} className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5">
                              <span className="font-mono text-muted-foreground">{run.frame}</span>
                              {item.kind ? <KindChip kind={item.kind} /> : <span className="font-mono">{item.what}</span>}
                              <span className="text-destructive [overflow-wrap:anywhere]">{item.reason}</span>
                              {item.summary ? <span className="text-muted-foreground">{item.summary}</span> : null}
                            </li>
                          )),
                        )}
                      </ul>
                    ) : null}
                  </div>
                </AccordionContent>
              </AccordionItem>
            ))}
          </Accordion>
          <div className={cn(THINKER_GRID, "h-11 border-t font-semibold")}>
            <span>Total</span>
            <span className={NUM}>{formatInt(total.runs)}</span>
            <span className={NUM}>{formatInt(total.notes)}</span>
            <span className={NUM}>{formatInt(total.rejected)}</span>
            <span className={NUM}>{formatInt(total.input)}</span>
            <span className={NUM}>{formatInt(total.output)}</span>
            <span className={NUM}>{formatCost(total.cost)}</span>
            <span />
            <span aria-hidden="true" />
          </div>
        </div>
      </Panel>

      {manifest.idle.length > 0 ? (
        <Panel title="Thinkers with nothing to work on" description="they never ran on this board, and why" id="idle">
          <ul className="m-0 flex list-none flex-col gap-3 p-0 text-[13px]">
            {manifest.idle.map((entry) => (
              <li key={entry.thinker} className="flex flex-col items-start gap-1 sm:flex-row sm:gap-3">
                <ThinkerChip thinker={entry.thinker} type={entry.type} className="shrink-0" />
                <span className="text-muted-foreground [overflow-wrap:anywhere]">{idleReason(entry)}</span>
              </li>
            ))}
          </ul>
        </Panel>
      ) : null}

      {models.length > 0 ? (
        <Panel title="Usage per model" description="runs that named a model" flush>
          <DataTable columns={modelColumns} rows={models} rowKey={(row) => row.model} />
        </Panel>
      ) : null}
    </PageGrid>
  );
}
