"use client";

import { ArrowDown, ArrowUp } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";

import { DataTable, type Column } from "@/components/DataTable";
import { KindChip } from "@/components/KindChip";
import { ThinkerChip } from "@/components/ThinkerChip";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { formatCost, formatDateTime, formatInt, formatSeconds, shortFrameKey } from "@/lib/format";
import { runSeconds } from "@/lib/pipeline";
import type { Run } from "@/lib/types";

import { ToneBadge } from "./ToneBadge";

const faint = (text: string) => <span className="text-faint">{text}</span>;

/** How a run ended, whether a later run replaced it, and the first line of its error. */
export function RunStatus({ run }: { run: Run }) {
  const tone = run.status === "failed" ? "red" : run.error !== null || run.status !== "done" ? "warn" : "muted";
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

type SortKey = "started" | "thinker" | "seconds" | "input" | "output" | "cost" | "notes" | "rejected";

const VALUE: Record<SortKey, (run: Run) => number | string> = {
  started: (run) => run.started_at,
  thinker: (run) => run.thinker,
  seconds: (run) => runSeconds(run) ?? -1,
  input: (run) => run.input_tokens,
  output: (run) => run.output_tokens,
  cost: (run) => run.cost_usd,
  notes: (run) => run.notes,
  rejected: (run) => run.rejected,
};

interface RunTableProps {
  runs: readonly Run[];
  /** A field that filters the rows by thinker, frame, model or status. */
  filter?: boolean;
  /** Leaves the thinker column out, for the runs of one thinker. */
  hideThinker?: boolean;
  /** Shows the first rows only, with a line that says how many are left out. */
  limit?: number;
}

/** One row per run with its time, tokens and cost. A click on a column title sorts by it. */
export function RunTable({ runs, filter = false, hideThinker = false, limit }: RunTableProps) {
  const [sort, setSort] = useState<{ key: SortKey; down: boolean }>({ key: "started", down: true });
  const [text, setText] = useState("");
  const [all, setAll] = useState(false);

  const rows = useMemo(() => {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean);
    const hay = (run: Run) => `${run.thinker} ${run.frame} ${run.model ?? ""} ${run.status} ${run.version} ${run.started_at.slice(0, 10)}`.toLowerCase();
    const kept = words.length > 0 ? runs.filter((run) => words.every((word) => hay(run).includes(word))) : [...runs];
    const value = VALUE[sort.key];
    return kept.sort((a, b) => {
      const [x, y] = [value(a), value(b)];
      const order = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
      return sort.down ? -order : order;
    });
  }, [runs, text, sort]);

  const head = (key: SortKey, label: string): ReactNode => (
    <Button
      type="button"
      variant="ghost"
      size="xs"
      className="-ml-2.5 text-muted-foreground hover:text-foreground"
      onClick={() => setSort((now) => ({ key, down: now.key === key ? !now.down : key !== "thinker" }))}
      aria-label={`Sort by ${label}`}
    >
      {label}
      {sort.key === key ? sort.down ? <ArrowDown className="size-3" aria-hidden="true" /> : <ArrowUp className="size-3" aria-hidden="true" /> : null}
    </Button>
  );

  const columns: Column<Run>[] = [
    { id: "started", header: head("started", "Started"), nowrap: true, cell: (run) => (run.started_at ? <span className="tabular-nums">{formatDateTime(run.started_at)}</span> : faint("not recorded")) },
    ...(hideThinker ? [] : [{ id: "thinker", header: head("thinker", "Thinker"), nowrap: true, cell: (run: Run) => <ThinkerChip thinker={run.thinker} type={run.type} /> }]),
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
    { id: "status", header: "Status", cell: (run) => <RunStatus run={run} /> },
    { id: "model", header: "Model", nowrap: true, cell: (run) => (run.model ? <span className="font-mono">{run.model}</span> : faint("none")) },
    { id: "version", header: "Version", nowrap: true, cell: (run) => <span className="text-muted-foreground tabular-nums">{run.version}</span> },
    { id: "seconds", header: head("seconds", "Time"), numeric: true, cell: (run) => formatSeconds(runSeconds(run)) },
    { id: "input", header: head("input", "Input tokens"), numeric: true, cell: (run) => formatInt(run.input_tokens) },
    { id: "output", header: head("output", "Output tokens"), numeric: true, cell: (run) => formatInt(run.output_tokens) },
    { id: "cost", header: head("cost", "Cost"), numeric: true, cell: (run) => formatCost(run.cost_usd) },
    { id: "notes", header: head("notes", "Notes"), numeric: true, cell: (run) => formatInt(run.notes) },
    { id: "rejected", header: head("rejected", "Rejected"), numeric: true, cell: (run) => formatInt(run.rejected) },
  ];

  const shown = limit && !all ? rows.slice(0, limit) : rows;
  const rejections = shown.flatMap((run) => run.rejections.map((item) => ({ run, item })));

  return (
    <div className="flex flex-col">
      {filter ? (
        <div className="flex flex-wrap items-center gap-3 px-5 pb-3">
          <Input value={text} onChange={(event) => setText(event.target.value)} placeholder="judge.finding partial 2026-11-28" aria-label="Filter the runs by thinker, frame, model, status or day" className="max-w-sm" />
          <span className="text-[13px] text-muted-foreground tabular-nums">
            {formatInt(rows.length)} of {formatInt(runs.length)} runs, {formatCost(rows.reduce((sum, run) => sum + run.cost_usd, 0))}
          </span>
        </div>
      ) : null}
      <div className="overflow-x-auto">
        <DataTable columns={columns} rows={shown} rowKey={(run, index) => `${run.thinker}:${run.frame_key}:${run.started_at}:${index}`} empty="No run matches." />
      </div>
      {shown.length < rows.length ? (
        <Button type="button" variant="link" size="sm" className="mx-5 my-3 self-start" onClick={() => setAll(true)}>
          Show the other {formatInt(rows.length - shown.length)} runs
        </Button>
      ) : null}
      {rejections.length > 0 ? (
        <ul className="flex list-none flex-col gap-1.5 px-5 pt-3 pb-1 text-[13px]" aria-label="Refused by the write gate">
          {rejections.map(({ run, item }, index) => (
            <li key={index} className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5">
              <span className="font-mono text-muted-foreground">{hideThinker ? run.frame : `${run.thinker} ${run.frame}`}</span>
              {item.kind ? <KindChip kind={item.kind} /> : <span className="font-mono">{item.what}</span>}
              <span className="text-destructive [overflow-wrap:anywhere]">{item.reason}</span>
              {item.summary ? <span className="text-muted-foreground">{item.summary}</span> : null}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
