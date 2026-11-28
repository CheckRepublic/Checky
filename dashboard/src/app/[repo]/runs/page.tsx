import type { Metadata } from "next";

import { Chip } from "@/components/Chip";
import { DataTable, type Column } from "@/components/DataTable";
import { EmptyState } from "@/components/EmptyState";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { ThinkerChip, ThinkerTypeChip } from "@/components/ThinkerChip";
import { Tiles } from "@/components/Tiles";
import { getManifest } from "@/lib/board";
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
    return (
      <div className="stack">
        <PageHeader eyebrow="Runs and cost" title={manifest?.display_name ?? repo} />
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
      thinker = { thinker: run.thinker, type: run.type, ...emptySum() };
      byThinker.set(run.thinker, thinker);
    }
    add(thinker, run);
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
  const models = [...byModel.values()].sort((a, b) => b.cost - a.cost);
  const withoutModel = notesByType.deterministic + notesByType.feeder;
  const failed = manifest.runs.filter((run) => run.error !== null).length;
  const replaced = manifest.runs.filter((run) => !run.current).length;
  const usage = manifest.usage;
  const differs =
    Math.abs(usage.cost_usd - total.cost) > 0.00005 || usage.input_tokens !== total.input || usage.output_tokens !== total.output;

  const thinkerColumns: Column<ThinkerRow>[] = [
    { id: "thinker", header: "Thinker", nowrap: true, cell: (row) => <ThinkerChip thinker={row.thinker} type={row.type} />, footer: "Total" },
    { id: "type", header: "Type", nowrap: true, cell: (row) => <span className="muted">{THINKER_TYPE_LABEL[row.type] ?? row.type}</span> },
    { id: "runs", header: "Runs", numeric: true, cell: (row) => formatInt(row.runs), footer: formatInt(total.runs) },
    { id: "notes", header: "Notes", numeric: true, cell: (row) => formatInt(row.notes), footer: formatInt(total.notes) },
    { id: "rejected", header: "Rejected", numeric: true, cell: (row) => formatInt(row.rejected), footer: formatInt(total.rejected) },
    { id: "input", header: "Input tokens", numeric: true, cell: (row) => formatInt(row.input), footer: formatInt(total.input) },
    { id: "output", header: "Output tokens", numeric: true, cell: (row) => formatInt(row.output), footer: formatInt(total.output) },
    { id: "cost", header: "Cost", numeric: true, cell: (row) => formatCost(row.cost), footer: formatCost(total.cost) },
    {
      id: "share",
      header: "Share of cost",
      cell: (row) => (row.cost > 0 ? <Share value={row.cost} total={total.cost} type={row.type} /> : <span className="faint">no model call</span>),
    },
  ];

  const modelColumns: Column<ModelRow>[] = [
    { id: "model", header: "Model", nowrap: true, cell: (row) => <span className="mono">{row.model}</span> },
    { id: "runs", header: "Runs", numeric: true, cell: (row) => formatInt(row.runs) },
    { id: "input", header: "Input tokens", numeric: true, cell: (row) => formatInt(row.input) },
    { id: "output", header: "Output tokens", numeric: true, cell: (row) => formatInt(row.output) },
    { id: "cost", header: "Cost", numeric: true, cell: (row) => formatCost(row.cost) },
    { id: "share", header: "Share of cost", cell: (row) => <Share value={row.cost} total={total.cost} /> },
  ];

  const runColumns: Column<Run>[] = [
    { id: "thinker", header: "Thinker", nowrap: true, cell: (run) => <ThinkerChip thinker={run.thinker} type={run.type} />, footer: "Total" },
    { id: "version", header: "Version", nowrap: true, cell: (run) => <span className="mono">{run.version}</span> },
    {
      id: "frame",
      header: "Frame",
      nowrap: true,
      cell: (run) => {
        // two rows can share a label, for example "head" before and after a new commit
        const key = shortFrameKey(run.frame_key);
        return (
          <span className="mono muted" title={run.frame_key || undefined}>
            {run.frame}
            {key ? <span className="faint"> {key}</span> : null}
          </span>
        );
      },
    },
    {
      id: "status",
      header: "Status",
      cell: (run) => (
        <span className={styles.status}>
          <Chip tone={run.error || /fail|error/i.test(run.status) ? "out" : "neutral"}>{run.status || "unknown"}</Chip>
          {run.current ? null : <span className="faint">replaced by a later run</span>}
          {run.error ? <span className={styles.error}>{run.error}</span> : null}
        </span>
      ),
    },
    { id: "model", header: "Model", nowrap: true, cell: (run) => (run.model ? <span className="mono">{run.model}</span> : <span className="faint">none</span>) },
    { id: "input", header: "Input tokens", numeric: true, cell: (run) => formatInt(run.input_tokens), footer: formatInt(total.input) },
    { id: "output", header: "Output tokens", numeric: true, cell: (run) => formatInt(run.output_tokens), footer: formatInt(total.output) },
    { id: "cost", header: "Cost", numeric: true, cell: (run) => formatCost(run.cost_usd), footer: formatCost(total.cost) },
    { id: "notes", header: "Notes", numeric: true, cell: (run) => formatInt(run.notes), footer: formatInt(total.notes) },
    { id: "rejected", header: "Rejected", numeric: true, cell: (run) => formatInt(run.rejected), footer: formatInt(total.rejected) },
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
          { label: "Cost", value: formatCost(usage.cost_usd), hint: "spent on this board, all runs" },
          { label: "Input tokens", value: formatInt(usage.input_tokens), hint: "all runs" },
          { label: "Output tokens", value: formatInt(usage.output_tokens), hint: "all runs" },
          {
            label: "Runs",
            value: formatInt(total.runs),
            hint: `${byThinker.size} thinkers${replaced > 0 ? `, ${formatInt(replaced)} replaced` : ""}${failed > 0 ? `, ${failed} with an error` : ""}`,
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
          The totals in the manifest ({formatCost(usage.cost_usd)}, {formatInt(usage.input_tokens)} input and{" "}
          {formatInt(usage.output_tokens)} output tokens) differ from the sum of the runs below ({formatCost(total.cost)},{" "}
          {formatInt(total.input)} and {formatInt(total.output)}). The tiles show the manifest.
        </p>
      ) : null}

      <div className="grid">
        <Panel title="Usage per thinker" tag={replaced > 0 ? "sorted by cost, notes of current runs only" : "sorted by cost"} flush>
          <DataTable columns={thinkerColumns} rows={thinkers} rowKey={(row) => row.thinker} />
        </Panel>

        {models.length > 0 ? (
          <Panel title="Usage per model" flush>
            <DataTable columns={modelColumns} rows={models} rowKey={(row) => row.model} />
          </Panel>
        ) : null}

        <Panel
          title="Runs"
          tag={`${manifest.runs.length} runs in the order of the export${replaced > 0 ? ", note totals of current runs only" : ""}`}
          flush
        >
          <DataTable columns={runColumns} rows={manifest.runs} rowKey={(run, index) => `${run.thinker}:${run.frame_key || run.frame}:${index}`} />
        </Panel>
      </div>
    </div>
  );
}
