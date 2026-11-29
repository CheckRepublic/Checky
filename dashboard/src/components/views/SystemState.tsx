"use client";

import { AlertTriangle, CheckCircle2, ChevronDown, CircleX, Loader2, Play, RotateCcw, Square } from "lucide-react";
import { useActionState, useEffect, useMemo, useState } from "react";

import { AppLink } from "@/components/AppLink";
import { KindChip } from "@/components/KindChip";
import { Panel } from "@/components/Panel";
import { ThinkerChip, ThinkerTypeChip } from "@/components/ThinkerChip";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { formatCost, formatDateTime, formatInt, formatSeconds } from "@/lib/format";
import { pace, type LiveCall, type LiveCommand, type LiveEvent, type LiveStatus } from "@/lib/liveStatus";
import { dotKey, runSeconds, statusOf, type DotStatus, type ThinkerState } from "@/lib/pipeline";
import { runNow, type RunNowState } from "@/lib/runNowAction";
import type { PipelineSource, ProviderBudget, Run } from "@/lib/types";
import { cn } from "@/lib/utils";

import { useLive } from "./LiveContext";
import { StopBadge } from "./StopBadge";
import { PipelineCanvas, StatusDot, statusText } from "./PipelineCanvas";
import { RunTable } from "./RunTable";

/** What the last round was, from the export, for the time when no status file exists. */
export interface LastRound {
  source: string;
  finished_at: string;
  runs: number;
  cost_usd: number;
}

interface SystemStateProps {
  repo: string;
  states: ThinkerState[];
  sources: PipelineSource[];
  levels: { level: number; name: string }[];
  /** The runs a replay plays, in the order they started. null: the export has no run with its times. */
  replay: { label: string; runs: Run[] } | null;
  lastRound: LastRound | null;
  budget: Record<string, ProviderBudget>;
  /** An admin may start a round. */
  canRun: boolean;
  /** A round this server started has not ended yet. */
  started: boolean;
}

const REPLAY_AT_MOST_MS = 30_000;

/**
 * When each run of a replay is shown. A replay is not to scale: a run of milliseconds would not be seen and
 * one of twenty minutes would be all there is, so the shown time grows with the logarithm of the real one.
 */
function schedule(runs: readonly Run[]): {
  items: { run: Run; start: number; end: number }[];
  total: number;
} {
  const lengths = runs.map((run) => 260 + 620 * Math.log10(1 + (runSeconds(run) ?? 0)));
  const scale = Math.min(
    1,
    REPLAY_AT_MOST_MS /
      Math.max(
        1,
        lengths.reduce((sum, length) => sum + length, 0),
      ),
  );
  let at = 0;
  const items = runs.map((run, index) => {
    const start = at;
    at += (lengths[index] ?? 0) * scale;
    return { run, start, end: at };
  });
  return { items, total: at };
}

/** A progress bar. Without a share it moves on its own: work is going on, how much is left is not known. */
function Bar({ share, tone = "primary", className }: { share: number | null; tone?: "primary" | "destructive"; className?: string }) {
  const fill = tone === "destructive" ? "bg-destructive" : "bg-primary";
  return (
    <div
      className={cn("relative h-2 overflow-hidden rounded-full bg-muted", className)}
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={share === null ? undefined : Math.round(share * 100)}
    >
      {share === null ? (
        <i className={cn("bar-indeterminate absolute inset-y-0 w-1/3 rounded-full", fill)} />
      ) : (
        <i
          className={cn("bar-active block h-full rounded-full transition-[width] duration-500", fill)}
          style={{
            width: `${Math.max(2, Math.round(Math.min(1, share) * 100))}%`,
          }}
        />
      )}
    </div>
  );
}

function RunNow({ repo, started, budget }: { repo: string; started: boolean; budget: Record<string, ProviderBudget> }) {
  const [state, action, pending] = useActionState(runNow.bind(null, repo), {
    error: null,
    started,
  } as RunNowState);
  const [asking, setAsking] = useState(false);
  if (state.started && !state.error) {
    return (
      <span className="inline-flex items-center gap-2 text-[13px] text-muted-foreground" role="status">
        <Loader2 className="size-4 animate-spin text-primary" aria-hidden="true" />
        Starting the round. It fetches the sources first.
      </span>
    );
  }
  if (!asking) {
    return (
      <span className="flex flex-wrap items-center gap-2">
        <Button type="button" size="sm" variant="secondary" onClick={() => setAsking(true)}>
          <Play aria-hidden="true" />
          Run now
        </Button>
        {state.error ? (
          <span className="text-[13px] text-destructive" role="alert">
            {state.error}
          </span>
        ) : null}
      </span>
    );
  }
  const today = Object.entries(budget)
    .map(([provider, item]) => `${provider} ${formatCost(item.spent_today_usd)}${item.per_day_usd !== null ? ` of ${formatCost(item.per_day_usd)}` : ""} today`)
    .join(", ");
  return (
    <form action={action} className="flex flex-wrap items-center gap-2 text-[13px]">
      <span className="text-muted-foreground">Fetch the sources and run what is new. A new commit runs the model thinkers again and costs money.{today ? ` Spent: ${today}.` : ""}</span>
      <Button type="submit" size="sm" disabled={pending}>
        {pending ? "Starting" : "Start the round"}
      </Button>
      <Button type="button" size="sm" variant="ghost" onClick={() => setAsking(false)}>
        Cancel
      </Button>
    </form>
  );
}

/** The runs of one thinker, with what it reads and writes. */
function ThinkerDetail({ repo, state, sources }: { repo: string; state: ThinkerState; sources: readonly PipelineSource[] }) {
  const { thinker } = state;
  const reads = sources.filter((source) => source.thinkers.includes(thinker.id)).map((source) => source.name);
  const cost = state.runs.reduce((sum, run) => sum + run.cost_usd, 0);
  return (
    <Panel
      id="thinker"
      title={<ThinkerChip thinker={thinker.id} type={thinker.type} />}
      description={`level E${thinker.level}, once per ${thinker.frame === "repo" ? "repository" : thinker.frame}, version ${thinker.version}`}
      actions={<ThinkerTypeChip type={thinker.type} />}
      flush
    >
      <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-2 px-5 pb-4 text-[13px]">
        <dt className="text-muted-foreground">Reads</dt>
        <dd className="flex flex-wrap items-center gap-1.5">
          {reads.map((name) => (
            <span key={name} className="rounded-full border border-dashed border-border-strong bg-muted px-2 py-0.5 text-[12px]">
              {name}
            </span>
          ))}
          {thinker.consumes.map((need) => (
            <span key={need.kind} className="inline-flex items-center gap-1">
              <KindChip kind={need.kind} />
              {need.optional ? <span className="text-faint">optional</span> : null}
            </span>
          ))}
        </dd>
        <dt className="text-muted-foreground">Writes</dt>
        <dd className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
          {state.produces.map((item) => (
            <span key={item.kind} className="inline-flex items-center gap-1.5">
              <KindChip kind={item.kind} />
              <span className="text-muted-foreground tabular-nums">{formatInt(item.notes)}</span>
            </span>
          ))}
          {state.produces.length === 0 ? <span className="text-faint">relations only</span> : null}
        </dd>
        <dt className="text-muted-foreground">Spent</dt>
        <dd className="tabular-nums">
          {formatCost(cost)} in {formatInt(state.runs.length)} runs, <AppLink href={`/${repo}/runs/cost#runs`}>every run on the cost page</AppLink>
        </dd>
      </dl>
      {state.runs.length > 0 ? <RunTable runs={state.runs} hideThinker limit={12} /> : <p className="px-5 pb-4 text-[13px] text-muted-foreground">This thinker never ran on this board.</p>}
    </Panel>
  );
}

/** The answers of a model as they come in: a decision model answers thousands of times in a fraction of a second each. */
function ModelCall({ call, count }: { call: LiveCall; count: number }) {
  return (
    <span className="flex basis-full flex-wrap items-center gap-x-2 gap-y-0.5 text-[13px] text-muted-foreground tabular-nums">
      <span className={cn("inline-flex size-2 rounded-full", call.kind === "decision_model" ? "bg-dm-border" : "bg-llm-strong")} aria-hidden="true" />
      <span>
        {formatInt(count)} {count === 1 ? "answer" : "answers"} from <span className="font-mono">{call.model}</span>, the last in {formatSeconds(call.seconds)}
      </span>
      {call.answer ? (
        <span key={count} className="answer-in rounded-md bg-dm-bg px-1.5 font-mono text-[12px] text-dm">
          {call.answer}
        </span>
      ) : (
        <span>{formatInt(call.tokens)} tokens</span>
      )}
    </span>
  );
}

const SOURCE_TITLE: Record<string, string> = {
  rebuild: "Rebuilding from zero",
  watch: "Round of the watcher",
  once: "Round started from this page",
  run: "Run from the command line",
  ask: "Answering a question",
  review: "Following a verdict",
  demo: "Demo: analysing the next commit",
};
const sourceTitle = (source: string): string => SOURCE_TITLE[source] ?? `Round started by ${source}`;

const ago = (now: number, iso: string | null | undefined): string => (iso ? formatSeconds(Math.max(0, (now - Date.parse(iso)) / 1000)) : "");

/** One run that ended in the round: how it ended, how long it took, what it cost, and its error. */
function EventRow({ item }: { item: LiveEvent }) {
  const status: DotStatus = item.status === "skipped" ? "waits" : item.status;
  return (
    <li className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-baseline gap-x-2.5 py-1.5">
      <StatusDot status={status} className="translate-y-0.5" />
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5">
          <ThinkerChip thinker={item.thinker} />
          <span className="font-mono text-muted-foreground">{item.frame}</span>
          <span className={cn("text-xs", item.status === "done" ? "text-muted-foreground" : item.status === "failed" ? "text-destructive" : "text-warning")}>{statusText(status)}</span>
        </span>
        <StopBadge error={item.error} />
        {item.error ? <span className={cn("text-xs [overflow-wrap:anywhere]", item.status === "failed" ? "text-destructive" : "text-warning")}>{item.error}</span> : null}
      </span>
      <span className="text-right text-xs whitespace-nowrap text-muted-foreground tabular-nums">
        {formatInt(item.notes)} notes, {formatSeconds(item.seconds)}
        {item.cost_usd > 0 ? `, ${formatCost(item.cost_usd)}` : ""}
      </span>
    </li>
  );
}

/** What the command that the page started printed. Admins only, opened when it went wrong. */
function CommandOutput({ command, now }: { command: LiveCommand; now: number }) {
  return (
    <details className="group/out rounded-lg border border-border bg-muted/40 text-[13px]" open={command.problem !== null}>
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-2 gap-y-1 px-3 py-2 [&::-webkit-details-marker]:hidden">
        <ChevronDown className="size-4 shrink-0 text-muted-foreground transition-transform group-open/out:rotate-180" aria-hidden="true" />
        <span className="font-mono">checky {command.command}</span>
        {command.ended_at === null ? (
          <span className="text-primary">running for {ago(now, command.started_at)}</span>
        ) : command.problem ? (
          <span className="text-destructive">{command.problem}</span>
        ) : (
          <span className="text-success">ended well</span>
        )}
        <span className="text-muted-foreground">output of the command</span>
      </summary>
      <pre className="m-0 max-h-72 overflow-auto border-t border-border px-3 py-2 font-mono text-[12px] leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">
        {command.tail || "nothing printed yet"}
      </pre>
    </details>
  );
}

/** The runs of the round, newest first: the first six, the rest behind a button. */
function Activity({ status }: { status: LiveStatus }) {
  const [all, setAll] = useState(false);
  const events = [...(status.events ?? [])].reverse();
  if (events.length === 0) return null;
  const shown = all ? events : events.slice(0, 6);
  return (
    <div className="flex flex-col">
      <h3 className="m-0 text-[13px] font-semibold text-muted-foreground">Runs of this round, newest first</h3>
      <ul className="m-0 flex list-none flex-col divide-y p-0 text-[13px]" aria-live="off">
        {shown.map((item) => (
          <EventRow key={`${item.thinker}|${item.frame_key}|${item.ended_at}`} item={item} />
        ))}
      </ul>
      {events.length > shown.length ? (
        <button type="button" className="self-start pt-1 text-[13px] text-primary hover:underline" onClick={() => setAll(true)}>
          Show the other {events.length - shown.length}
        </button>
      ) : null}
    </div>
  );
}

const TONE_CARD = {
  running: "border-primary/50",
  failed: "border-destructive bg-danger-bg",
  silent: "border-warning-strong bg-warning-bg",
  idle: "",
} as const;

/** The live strip, the pipeline and the detail of the selected thinker. */
export function SystemState({ repo, states, sources, levels, replay, lastRound, budget, canRun, started }: SystemStateProps) {
  const live = useLive();
  const { status, now } = live;
  const [selected, setSelected] = useState<string | null>(null);

  // ---- a replay ----
  const plan = useMemo(() => (replay ? schedule(replay.runs) : null), [replay]);
  const [clock, setClock] = useState<number | null>(null);
  const playing = clock !== null;
  useEffect(() => {
    if (!playing || !plan) return;
    const began = performance.now();
    const timer = setInterval(() => {
      const at = performance.now() - began;
      setClock(at >= plan.total ? null : at);
    }, 80);
    return () => clearInterval(timer);
  }, [playing, plan]);
  const replaying = playing && plan && !live.running ? { at: clock, ...plan } : null;
  const nowPlaying = replaying ? replaying.items.findLast((item) => item.start <= replaying.at) : undefined;

  // what each dot shows: the round under way, or a replay, over the state of the export
  const overlay = new Map<string, DotStatus>();
  if (live.running && status) {
    // a rebuild computes everything again: every dot waits for its turn
    if (status.source === "rebuild") for (const state of states) for (const dot of state.dots) overlay.set(dotKey(state.thinker.id, dot.frame), "pending");
    for (const [key, value] of live.ended) overlay.set(key, value);
    if (status.current) overlay.set(dotKey(status.current.thinker, status.current.frame_key), "running");
  } else if (live.failed && status) {
    // a round that broke: its runs show how they ended until the next round starts
    for (const [key, value] of live.ended) overlay.set(key, value);
  } else if (replaying) {
    for (const item of replaying.items) {
      const key = dotKey(item.run.thinker, item.run.frame_key);
      if (replaying.at >= item.end) overlay.set(key, statusOf(item.run));
      else if (replaying.at >= item.start) overlay.set(key, "running");
      else if (!overlay.has(key)) overlay.set(key, "pending");
    }
  }

  const current = live.running ? status?.current : null;
  const running = current
    ? {
        thinker: current.thinker,
        progress: current.total ? (current.done ?? 0) / current.total : null,
        call: current.last_call ? { ...current.last_call, count: current.calls ?? 0 } : null,
      }
    : replaying && nowPlaying
      ? {
          thinker: nowPlaying.run.thinker,
          progress: (replaying.at - nowPlaying.start) / Math.max(1, nowPlaying.end - nowPlaying.start),
        }
      : null;

  const selectedState = states.find((state) => state.thinker.id === selected) ?? null;
  const liveBudget = status?.budget ?? budget;
  const tone = live.running ? "running" : live.failed ? "failed" : live.silent ? "silent" : "idle";
  const type = (id: string) => states.find((state) => state.thinker.id === id)?.thinker.type;
  const notDone = status?.failed ?? 0;

  return (
    <>
      <Card className={cn("col-span-full flex flex-col gap-3 px-5 py-4 transition-colors", TONE_CARD[tone])} aria-live="polite">
        {live.running && status ? (
          <>
            <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-1">
              <div className="flex min-w-0 flex-col gap-1">
                <span className="flex items-center gap-2 text-[15px] font-semibold">
                  <Loader2 className="size-4 shrink-0 animate-spin text-primary" aria-hidden="true" />
                  {sourceTitle(status.source)}
                </span>
                <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-[14px]">
                  {current ? (
                    <>
                      <span className="text-muted-foreground">now</span>
                      <ThinkerChip thinker={current.thinker} type={type(current.thinker)} />
                      <span className="text-muted-foreground">on</span>
                      <span className="font-mono">{current.frame}</span>
                      <span className="text-muted-foreground tabular-nums">for {ago(now, current.started_at)}</span>
                      {current.last_call ? <ModelCall call={current.last_call} count={current.calls ?? 0} /> : null}
                    </>
                  ) : (
                    <span className="flex min-w-0 flex-col">
                      <span>{status.phase ? `${status.phase[0]?.toUpperCase()}${status.phase.slice(1)}` : "Looking for thinkers with new input"}</span>
                      {status.phase && status.detail ? <span className="font-mono text-xs text-muted-foreground [overflow-wrap:anywhere]">{status.detail}</span> : null}
                    </span>
                  )}
                </span>
              </div>
              <span className="text-[13px] text-muted-foreground tabular-nums">
                started {ago(now, status.round_started_at)} ago, last sign {ago(now, status.updated_at)} ago
              </span>
            </div>
            <Bar share={status.steps > 0 && !status.phase ? status.step / status.steps : null} />
            <div className="flex flex-wrap justify-between gap-x-6 gap-y-1 text-[13px] text-muted-foreground tabular-nums">
              <span>
                {status.steps > 0 ? `step ${formatInt(status.step)} of ${formatInt(status.steps)}${status.round > 1 ? `, pass ${status.round}` : ""}, ` : ""}
                {formatInt(status.ran)} ran
                {notDone > 0 ? <span className="text-warning">, {formatInt(notDone)} not done</span> : null}
                {status.steps > 0 ? ", the others had no new input" : ""}
              </span>
              {current?.total ? (
                <span>
                  {current.thinker}: {formatInt(current.done ?? 0)} of {formatInt(current.total)}
                  {(() => {
                    const speed = pace(current.done, current.total, current.started_at, now);
                    return speed
                      ? `, ${speed.perSecond >= 1 ? `${speed.perSecond.toFixed(1)} per second` : `one every ${formatSeconds(1 / speed.perSecond)}`}, about ${formatSeconds(speed.secondsLeft)} left`
                      : "";
                  })()}
                </span>
              ) : null}
              <span>{formatCost(status.cost_usd + (current?.cost_usd ?? 0))} in this round</span>
            </div>
            <Activity status={status} />
          </>
        ) : replaying ? (
          <>
            <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
              <span className="flex min-w-0 flex-wrap items-center gap-2 text-[15px] font-semibold">
                <RotateCcw className="size-4 shrink-0 text-primary" aria-hidden="true" />
                Replay{nowPlaying ? ":" : ""}
                {nowPlaying ? (
                  <>
                    <ThinkerChip thinker={nowPlaying.run.thinker} type={nowPlaying.run.type} /> on <span className="font-mono">{nowPlaying.run.frame}</span>
                  </>
                ) : null}
              </span>
              <Button type="button" size="sm" variant="secondary" onClick={() => setClock(null)}>
                <Square aria-hidden="true" />
                Stop
              </Button>
            </div>
            <Bar share={replaying.at / Math.max(1, replaying.total)} />
            <div className="flex flex-wrap justify-between gap-x-6 gap-y-1 text-[13px] text-muted-foreground tabular-nums">
              <span>
                the {replay?.label} of {formatDateTime(replay?.runs[0]?.started_at)}, run {formatInt(replaying.items.filter((item) => item.start <= replaying.at).length)} of{" "}
                {formatInt(replaying.items.length)}
              </span>
              {nowPlaying ? <span>took {formatSeconds(runSeconds(nowPlaying.run))}</span> : null}
              <span>{formatCost(replaying.items.filter((item) => item.end <= replaying.at).reduce((sum, item) => sum + item.run.cost_usd, 0))} so far. A replay is not to scale.</span>
            </div>
          </>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
              <div className="flex min-w-0 flex-col gap-0.5">
                <span className="flex items-center gap-2 text-[15px] font-semibold">
                  {live.failed ? (
                    <CircleX className="size-4 shrink-0 text-destructive" aria-hidden="true" />
                  ) : live.silent ? (
                    <AlertTriangle className="size-4 shrink-0 text-warning-strong" aria-hidden="true" />
                  ) : (
                    <CheckCircle2 className="size-4 shrink-0 text-success" aria-hidden="true" />
                  )}
                  {live.failed && status
                    ? `${sourceTitle(status.source)}: it broke`
                    : live.silent
                      ? "No sign of life from the round"
                      : notDone > 0
                        ? "Nothing runs right now. The last round left work"
                        : "Nothing runs right now"}
                </span>
                <span className="text-[13px] text-muted-foreground tabular-nums">
                  {live.failed && status ? (
                    <>
                      <span className="text-destructive [overflow-wrap:anywhere]">{status.error ?? "no reason given"}</span>
                      {` ${ago(now, status.finished_at ?? status.updated_at)} ago, after ${formatInt(status.ran)} runs. The log file of the server has the whole error.`}
                    </>
                  ) : live.silent && status ? (
                    `${sourceTitle(status.source)} wrote its last status ${ago(now, status.updated_at)} ago and did not end. The process was stopped, or it hangs. The log file of the server says more.`
                  ) : status ? (
                    <>
                      Last round: {sourceTitle(status.source).toLowerCase()}, ended {ago(now, status.finished_at ?? status.updated_at)} ago,{" "}
                      {status.ran > 0 ? `${formatInt(status.ran)} runs${notDone > 0 ? `, ${formatInt(notDone)} not done` : ""}, ${formatCost(status.cost_usd)}` : "nothing had new input"}.
                      {status.interval ? ` The watcher looks again every ${formatSeconds(status.interval)}.` : ""}
                    </>
                  ) : lastRound ? (
                    <>
                      Last round with a run: {sourceTitle(lastRound.source).toLowerCase()}, ended {formatDateTime(lastRound.finished_at)}, {formatInt(lastRound.runs)} runs,{" "}
                      {formatCost(lastRound.cost_usd)}.
                    </>
                  ) : (
                    "No round was followed yet. The next run shows up here while it works."
                  )}
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {plan && plan.items.length > 0 ? (
                  <Button type="button" size="sm" variant="secondary" onClick={() => setClock(0)}>
                    <RotateCcw aria-hidden="true" />
                    Replay the last round
                  </Button>
                ) : null}
                {canRun ? <RunNow key={status?.finished_at ?? ""} repo={repo} started={started && !status?.finished_at} budget={liveBudget} /> : null}
              </div>
            </div>
            {(live.failed || notDone > 0) && status ? (
              <Activity
                status={{
                  ...status,
                  events: (status.events ?? []).filter((item) => item.status !== "done"),
                }}
              />
            ) : null}
          </>
        )}
        {live.command &&
        (live.command.ended_at === null ||
          (live.command.problem && !live.running) ||
          (live.running && status && Date.parse(live.command.started_at) >= Date.parse(status.round_started_at) - 60_000)) ? (
          // the output of a command the page started: while it runs, when it went wrong, or when it is the round under way
          <CommandOutput command={live.command} now={now} />
        ) : null}
        {!live.connected && status === null ? null : !live.connected ? <span className="text-xs text-warning">The connection for live updates is lost. The browser tries again.</span> : null}
      </Card>

      <Panel
        title="Pipeline"
        description="every thinker by level, with the state of its last attempt"
        info="Thinkers do not know each other: each reads note kinds from the board and writes others. An edge leads from a thinker that writes a kind to one that reads it. Point at a thinker to see who feeds it and who reads from it, and click it to see its runs. Point at any part of a card to see what it means. The picture is drawn from the catalogue of the running code, so a new thinker appears by itself."
      >
        <div className="max-md:hidden">
          <PipelineCanvas states={states} sources={sources} levels={levels} overlay={overlay} errors={live.errors} running={running} selected={selected} onSelect={setSelected} />
        </div>
        {/* A graph of this size cannot be read on a phone: the same thinkers as a list per level. */}
        <div className="flex flex-col gap-4 md:hidden">
          {levels.map((level) => (
            <section key={level.level} className="flex flex-col gap-2">
              <h3 className="text-[12px] font-semibold text-muted-foreground">
                E{level.level} {level.name}
              </h3>
              <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
                {states
                  .filter((state) => state.thinker.level === level.level)
                  .map((state) => (
                    <li key={state.thinker.id}>
                      <button
                        type="button"
                        className={cn(
                          "flex w-full items-center justify-between gap-3 rounded-lg border border-border bg-card px-2.5 py-2 text-left",
                          running?.thinker === state.thinker.id && "border-primary ring-2 ring-primary/40",
                        )}
                        onClick={() => setSelected(selected === state.thinker.id ? null : state.thinker.id)}
                        aria-pressed={selected === state.thinker.id}
                      >
                        <ThinkerChip thinker={state.thinker.id} type={state.thinker.type} className="min-w-0 truncate" />
                        <span className="flex shrink-0 flex-wrap items-center justify-end gap-[3px]">
                          {state.dots.map((dot) => {
                            const shown = overlay.get(dotKey(state.thinker.id, dot.frame)) ?? dot.status;
                            return <StatusDot key={dot.frame} status={shown} title={`${dot.label}: ${statusText(shown)}`} />;
                          })}
                        </span>
                      </button>
                    </li>
                  ))}
              </ul>
            </section>
          ))}
        </div>
      </Panel>

      {selectedState ? <ThinkerDetail repo={repo} state={selectedState} sources={sources} /> : null}
    </>
  );
}
