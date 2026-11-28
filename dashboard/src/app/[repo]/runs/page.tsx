import type { Metadata } from "next";

import { Chip } from "@/components/Chip";
import { DataTable, type Column } from "@/components/DataTable";
import { EmptyState } from "@/components/EmptyState";
import { KindChip } from "@/components/KindChip";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { ThinkerChip, ThinkerTypeChip } from "@/components/ThinkerChip";
import { Tiles } from "@/components/Tiles";
import { getManifest, listRepos } from "@/lib/board";
import { formatCost, formatDateTime, formatInt, formatPercent, shortFrameKey } from "@/lib/format";
import { THINKER_TYPE_LABEL } from "@/lib/levels";
import type { Run, ThinkerType } from "@/lib/types";

import styles from "./page.module.css";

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

function Share({ value, total, type }: { value: number; total: number; type?: ThinkerType }) {
  const share = total > 0 ? value / total : 0;
  return (
    <span className={styles.share}>
      <span className={styles.track}>
        <i className={type ? styles[type] : undefined} style={{ width: `${Math.round(share * 100)}%` }} />
      </span>
      <span className={styles.percent}>{formatPercent(share)}</span>
    </span>
  );
}

export default async function RunsPage(props: PageProps<"/[repo]/runs">) {
  const { repo } = await props.params;
  const manifest = await getManifest(repo);

  if (!manifest || manifest.runs.length === 0) {
    const known = manifest ? undefined : (await listRepos()).find((entry) => entry.name === repo);
    return (
      <div className="stack">
        <PageHeader eyebrow="Runs and cost" title={manifest?.display_name ?? known?.display_name ?? repo} />
        <EmptyState title="No run recorded yet" command="checky run">
          <p>After a run, this page lists every thinker with its tokens and its cost.</p>
        </EmptyState>
      </div>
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
    { id: "model", header: "Model", nowrap: true, cell: (row) => <span className="mono">{row.model}</span> },
    { id: "runs", header: "Runs", numeric: true, cell: (row) => formatInt(row.runs) },
    { id: "input", header: "Input tokens", numeric: true, cell: (row) => formatInt(row.input) },
    { id: "output", header: "Output tokens", numeric: true, cell: (row) => formatInt(row.output) },
    { id: "cost", header: "Cost", numeric: true, cell: (row) => formatCost(row.cost) },
    { id: "share", header: "Share of cost", cell: (row) => (total.cost > 0 ? <Share value={row.cost} total={total.cost} /> : <span className="faint">no cost recorded</span>) },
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
          <span className="mono" title={run.frame_key || undefined}>
            {run.frame}
            {key ? <span className="faint"> {key}</span> : null}
          </span>
        );
      },
    },
    {
      id: "detail",
      header: "Detail",
      nowrap: true,
      cell: (run) => (run.frame_key === "repo" ? <span className="faint">whole repository</span> : light.has(run.frame_key) ? <span className="faint">metrics only</span> : "full"),
    },
    {
      id: "status",
      header: "Status",
      cell: (run) => (
        <span className={styles.status}>
          <Chip tone={inTrouble(run) ? "out" : "neutral"}>{run.status || "unknown"}</Chip>
          {run.current ? null : <span className="faint">replaced by a later run</span>}
          {run.error ? <span className={styles.error}>{run.error}</span> : null}
        </span>
      ),
    },
    { id: "version", header: "Version", nowrap: true, cell: (run) => <span className="mono muted">{run.version}</span> },
    { id: "model", header: "Model", nowrap: true, cell: (run) => (run.model ? <span className="mono">{run.model}</span> : <span className="faint">none</span>) },
    { id: "input", header: "Input tokens", numeric: true, cell: (run) => formatInt(run.input_tokens) },
    { id: "output", header: "Output tokens", numeric: true, cell: (run) => formatInt(run.output_tokens) },
    { id: "cost", header: "Cost", numeric: true, cell: (run) => formatCost(run.cost_usd) },
    { id: "notes", header: "Notes", numeric: true, cell: (run) => formatInt(run.notes) },
    { id: "rejected", header: "Rejected", numeric: true, cell: (run) => formatInt(run.rejected) },
  ];

  return (
    <div className="stack">
      <PageHeader
        eyebrow="Runs and cost"
        title={`Token usage of the ${manifest.display_name} analysis`}
        meta={manifest.generated_at ? <span>exported {formatDateTime(manifest.generated_at)}</span> : null}
      >
        <span className={styles.key}>
          <ThinkerTypeChip type="deterministic" />
          <ThinkerTypeChip type="decision_model" />
          <ThinkerTypeChip type="llm" />
        </span>
      </PageHeader>

      <Tiles
        items={[
          {
            label: "Cost",
            value: formatCost(shown.cost_usd),
            hint: extra ? `of the analysis shown, ${formatCost(usage.cost_usd)} spent on this board in all` : analysis ? "of the analysis shown, nothing else was spent" : "spent on this board, all runs",
          },
          {
            label: "Input tokens",
            value: formatInt(shown.input_tokens),
            hint: extra ? `${formatInt(usage.input_tokens)} in all runs` : analysis ? "of the analysis shown" : "all runs",
          },
          {
            label: "Output tokens",
            value: formatInt(shown.output_tokens),
            hint: extra ? `${formatInt(usage.output_tokens)} in all runs` : analysis ? "of the analysis shown" : "all runs",
          },
          {
            label: "Runs",
            value: formatInt(total.runs),
            hint: `${byThinker.size} thinkers${lightRuns > 0 ? `, ${formatInt(lightRuns)} runs on snapshots with metrics only` : ""}${replaced > 0 ? `, ${formatInt(replaced)} replaced` : ""}${
              failed > 0 ? `, ${failed} to check` : ""
            }`,
          },
          {
            label: "Notes written",
            value: formatInt(total.notes),
            hint: `${formatInt(total.rejected)} rejected${replaced > 0 ? ", current runs only" : ""}`,
          },
          {
            label: "Without a model",
            value: formatPercent(total.notes > 0 ? withoutModel / total.notes : 0),
            hint: `${formatInt(withoutModel)} notes cost no tokens`,
          },
        ]}
      />

      {differs ? (
        <p className={styles.warning}>
          The totals in the manifest ({formatCost(usage.cost_usd)}, {formatInt(usage.input_tokens)} input and {formatInt(usage.output_tokens)} output tokens) differ
          from the sum of the runs below ({formatCost(total.cost)}, {formatInt(total.input)} and {formatInt(total.output)}).
        </p>
      ) : null}

      <div className="grid">
        <Panel
          title="Runs per thinker"
          tag={`${formatInt(total.runs)} runs of ${byThinker.size} thinkers, sorted by cost${replaced > 0 ? ", notes of current runs only" : ""}. Open a thinker to see its runs.`}
          flush
        >
          <div className={styles.thinkers} role="table" aria-label="Runs per thinker">
            <div className={`${styles.line} ${styles.head}`} role="row">
              <span role="columnheader">Thinker</span>
              <span role="columnheader">Type</span>
              <span role="columnheader" className={styles.num}>
                Runs
              </span>
              <span role="columnheader" className={styles.num}>
                Notes
              </span>
              <span role="columnheader" className={styles.num}>
                Rejected
              </span>
              <span role="columnheader" className={styles.num}>
                Input tokens
              </span>
              <span role="columnheader" className={styles.num}>
                Output tokens
              </span>
              <span role="columnheader" className={styles.num}>
                Cost
              </span>
              <span role="columnheader">Share of cost</span>
            </div>
            {thinkers.map((row) => (
              // A thinker with a run that failed or was skipped, or with refused notes, starts open.
              <details key={row.thinker} className={styles.thinker} open={row.trouble > 0 || row.rejected > 0}>
                <summary className={styles.line} role="row">
                  <span role="cell" className={styles.name}>
                    <ThinkerChip thinker={row.thinker} type={row.type} />
                    {row.trouble > 0 ? <Chip tone="out">{row.trouble} to check</Chip> : null}
                  </span>
                  <span role="cell" className="muted">
                    {THINKER_TYPE_LABEL[row.type] ?? row.type}
                  </span>
                  <span role="cell" className={styles.num}>
                    {formatInt(row.runs)}
                  </span>
                  <span role="cell" className={styles.num}>
                    {formatInt(row.notes)}
                  </span>
                  <span role="cell" className={styles.num}>
                    {formatInt(row.rejected)}
                  </span>
                  <span role="cell" className={styles.num}>
                    {formatInt(row.input)}
                  </span>
                  <span role="cell" className={styles.num}>
                    {formatInt(row.output)}
                  </span>
                  <span role="cell" className={styles.num}>
                    {formatCost(row.cost)}
                  </span>
                  <span role="cell">
                    {row.cost > 0 ? (
                      <Share value={row.cost} total={total.cost} type={row.type} />
                    ) : (
                      <span className="faint">{row.type === "llm" || row.type === "decision_model" ? "no cost recorded" : "no model call"}</span>
                    )}
                  </span>
                </summary>
                {/* The id lets a link open one thinker: the browser unfolds the line that holds the target. */}
                <div className={styles.runs} id={`runs-${row.thinker}`}>
                  <DataTable columns={runColumns} rows={[...row.list].sort(byFrame)} rowKey={(run, index) => `${run.frame_key || run.frame}:${index}`} />
                  {row.list.some((run) => run.rejections.length > 0) ? (
                    <ul className={styles.rejections}>
                      {row.list.flatMap((run, runIndex) =>
                        run.rejections.map((item, index) => (
                          <li key={`${runIndex}:${index}`}>
                            <span className="mono muted">{run.frame}</span>
                            {item.kind ? <KindChip kind={item.kind} /> : <span className="mono">{item.what}</span>}
                            <span className={styles.error}>{item.reason}</span>
                            {item.summary ? <span className="muted">{item.summary}</span> : null}
                          </li>
                        )),
                      )}
                    </ul>
                  ) : null}
                </div>
              </details>
            ))}
            <div className={`${styles.line} ${styles.foot}`} role="row">
              <span role="cell">Total</span>
              <span role="cell" />
              <span role="cell" className={styles.num}>
                {formatInt(total.runs)}
              </span>
              <span role="cell" className={styles.num}>
                {formatInt(total.notes)}
              </span>
              <span role="cell" className={styles.num}>
                {formatInt(total.rejected)}
              </span>
              <span role="cell" className={styles.num}>
                {formatInt(total.input)}
              </span>
              <span role="cell" className={styles.num}>
                {formatInt(total.output)}
              </span>
              <span role="cell" className={styles.num}>
                {formatCost(total.cost)}
              </span>
              <span role="cell" />
            </div>
          </div>
        </Panel>

        {models.length > 0 ? (
          <Panel title="Usage per model" tag="runs that named a model" flush>
            <DataTable columns={modelColumns} rows={models} rowKey={(row) => row.model} />
          </Panel>
        ) : null}
      </div>
    </div>
  );
}
