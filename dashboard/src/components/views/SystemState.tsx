"use client";

import { Play, Radio, RotateCcw, Square } from "lucide-react";
import { useRouter } from "next/navigation";
import { useActionState, useEffect, useMemo, useRef, useState } from "react";

import { AppLink } from "@/components/AppLink";
import { KindChip } from "@/components/KindChip";
import { Panel } from "@/components/Panel";
import { ThinkerChip, ThinkerTypeChip } from "@/components/ThinkerChip";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { formatCost, formatDateTime, formatInt, formatSeconds } from "@/lib/format";
import { SILENT_AFTER_MS, parseLiveStatus, type LiveStatus } from "@/lib/liveStatus";
import { dotKey, runSeconds, statusOf, type DotStatus, type ThinkerState } from "@/lib/pipeline";
import { runNow, type RunNowState } from "@/lib/runNowAction";
import type { PipelineSource, ProviderBudget, Run } from "@/lib/types";
import { cn } from "@/lib/utils";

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

interface Followed {
  /** null until the first event, or when no round was followed yet. */
  status: LiveStatus | null;
  /** What the runs of the round under way ended with, as the events told it: the export only knows after the round. */
  ended: { round: string; dots: Map<string, DotStatus> };
}

/** Follows the status file of the repo. */
function useLiveStatus(repo: string): Followed {
  const [followed, setFollowed] = useState<Followed>({ status: null, ended: { round: "", dots: new Map() } });
  useEffect(() => {
    const stream = new EventSource(`/api/${encodeURIComponent(repo)}/status`);
    stream.onmessage = (event) => {
      const status = parseLiveStatus(String(event.data));
      setFollowed((before) => {
        if (!status?.last || status.state !== "running") return { ...before, status };
        const dots = new Map(before.ended.round === status.round_started_at ? before.ended.dots : []);
        dots.set(dotKey(status.last.thinker, status.last.frame_key), status.last.status === "skipped" ? "waits" : status.last.status);
        return { status, ended: { round: status.round_started_at, dots } };
      });
    };
    // the browser connects again by itself after a break
    return () => stream.close();
  }, [repo]);
  return followed;
}

/** The time now, read again every few seconds, so "x seconds ago" moves. */
function useNow(everyMs: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), everyMs);
    return () => clearInterval(timer);
  }, [everyMs]);
  return now;
}

const REPLAY_AT_MOST_MS = 30_000;

/**
 * When each run of a replay is shown. A replay is not to scale: a run of milliseconds would not be seen and
 * one of twenty minutes would be all there is, so the shown time grows with the logarithm of the real one.
 */
function schedule(runs: readonly Run[]): { items: { run: Run; start: number; end: number }[]; total: number } {
  const lengths = runs.map((run) => 260 + 620 * Math.log10(1 + (runSeconds(run) ?? 0)));
  const scale = Math.min(1, REPLAY_AT_MOST_MS / Math.max(1, lengths.reduce((sum, length) => sum + length, 0)));
  let at = 0;
  const items = runs.map((run, index) => {
    const start = at;
    at += (lengths[index] ?? 0) * scale;
    return { run, start, end: at };
  });
  return { items, total: at };
}

function Bar({ share, pulse = false, className }: { share: number | null; pulse?: boolean; className?: string }) {
  return (
    <div className={cn("h-2 overflow-hidden rounded-full bg-muted", className)}>
      <i className={cn("block h-full rounded-full bg-primary transition-[width] duration-300", (share === null || pulse) && "animate-pulse", share === null && "w-1/4")} style={share === null ? undefined : { width: `${Math.round(Math.min(1, share) * 100)}%` }} />
    </div>
  );
}

function RunNow({ repo, started, budget }: { repo: string; started: boolean; budget: Record<string, ProviderBudget> }) {
  const [state, action, pending] = useActionState(runNow.bind(null, repo), { error: null, started } as RunNowState);
  const [asking, setAsking] = useState(false);
  if (state.started && !state.error) {
    return (
      <span className="text-[13px] text-muted-foreground" role="status">
        Round started. It fetches the sources first.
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
          {formatCost(cost)} in {formatInt(state.runs.length)} runs,{" "}
          <AppLink href={`/${repo}/runs/cost#runs`}>every run on the cost page</AppLink>
        </dd>
      </dl>
      {state.runs.length > 0 ? <RunTable runs={state.runs} hideThinker limit={12} /> : <p className="px-5 pb-4 text-[13px] text-muted-foreground">This thinker never ran on this board.</p>}
    </Panel>
  );
}

/** The live strip, the pipeline and the detail of the selected thinker. */
export function SystemState({ repo, states, sources, levels, replay, lastRound, budget, canRun, started }: SystemStateProps) {
  const router = useRouter();
  const { status, ended } = useLiveStatus(repo);
  const now = useNow(5000);
  const [selected, setSelected] = useState<string | null>(null);

  // ---- a round under way ----
  const live = status?.state === "running" && now - Date.parse(status.updated_at) < SILENT_AFTER_MS ? status : null;
  const silent = status?.state === "running" && !live;
  // the export is written right after a round: ask for the page data again then
  const wasLive = useRef(false);
  useEffect(() => {
    if (wasLive.current && !live) {
      const timer = setTimeout(() => router.refresh(), 4000);
      wasLive.current = false;
      return () => clearTimeout(timer);
    }
    wasLive.current = live !== null;
  }, [live, router]);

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
  const replaying = playing && plan && !live ? { at: clock, ...plan } : null;
  const nowPlaying = replaying ? replaying.items.findLast((item) => item.start <= replaying.at) : undefined;

  const overlay = new Map<string, DotStatus>();
  if (live) {
    if (ended.round === live.round_started_at) for (const [key, value] of ended.dots) overlay.set(key, value);
    if (live.current) overlay.set(dotKey(live.current.thinker, live.current.frame_key), "running");
  } else if (replaying) {
    for (const item of replaying.items) {
      const key = dotKey(item.run.thinker, item.run.frame_key);
      if (replaying.at >= item.end) overlay.set(key, statusOf(item.run));
      else if (replaying.at >= item.start) overlay.set(key, "running");
      else if (!overlay.has(key)) overlay.set(key, "pending");
    }
  }

  const running = live?.current
    ? { thinker: live.current.thinker, progress: live.current.total ? (live.current.done ?? 0) / live.current.total : null }
    : replaying && nowPlaying
      ? { thinker: nowPlaying.run.thinker, progress: (replaying.at - nowPlaying.start) / Math.max(1, nowPlaying.end - nowPlaying.start) }
      : null;

  const selectedState = states.find((state) => state.thinker.id === selected) ?? null;
  const liveBudget = status?.budget ?? budget;
  const ago = (iso: string) => formatSeconds(Math.max(0, (now - Date.parse(iso)) / 1000));

  return (
    <>
      <Card className="col-span-full flex flex-col gap-3 px-5 py-4" aria-live="polite">
        {live ? (
          <>
            <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
              <span className="flex min-w-0 flex-wrap items-center gap-2 text-[15px] font-semibold">
                <Radio className="size-4 shrink-0 animate-pulse text-primary" aria-hidden="true" />
                {live.current ? (
                  <>
                    Running <ThinkerChip thinker={live.current.thinker} /> on <span className="font-mono">{live.current.frame}</span>
                  </>
                ) : (
                  "Looking for new input"
                )}
              </span>
              <span className="text-[13px] text-muted-foreground tabular-nums">
                started by <span className="font-mono">{live.source}</span>, {ago(live.round_started_at)} ago
              </span>
            </div>
            <Bar share={live.steps > 0 ? live.step / live.steps : null} />
            <div className="flex flex-wrap justify-between gap-x-6 gap-y-1 text-[13px] text-muted-foreground tabular-nums">
              <span>
                step {formatInt(live.step)} of {formatInt(live.steps)}
                {live.round > 1 ? `, pass ${live.round}` : ""}, {formatInt(live.ran)} ran, the others had no new input
              </span>
              {live.current?.total ? (
                <span>
                  this thinker: {formatInt(live.current.done ?? 0)} of {formatInt(live.current.total)}
                </span>
              ) : null}
              <span>{formatCost(live.cost_usd + (live.current?.cost_usd ?? 0))} in this round</span>
            </div>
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
                the {replay?.label} of {formatDateTime(replay?.runs[0]?.started_at)}, run {formatInt(replaying.items.filter((item) => item.start <= replaying.at).length)} of {formatInt(replaying.items.length)}
              </span>
              {nowPlaying ? <span>took {formatSeconds(runSeconds(nowPlaying.run))}</span> : null}
              <span>
                {formatCost(replaying.items.filter((item) => item.end <= replaying.at).reduce((sum, item) => sum + item.run.cost_usd, 0))} so far. A replay is not to scale.
              </span>
            </div>
          </>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
            <div className="flex min-w-0 flex-col gap-0.5">
              <span className="text-[15px] font-semibold">{silent ? "No sign of life" : "Nothing runs right now"}</span>
              <span className="text-[13px] text-muted-foreground tabular-nums">
                {silent && status ? (
                  `A round started by ${status.source} wrote its last status ${ago(status.updated_at)} ago and did not end. The process was stopped.`
                ) : status ? (
                  <>
                    Last round: started by <span className="font-mono">{status.source}</span>, ended {ago(status.finished_at ?? status.updated_at)} ago,{" "}
                    {status.ran > 0 ? `${formatInt(status.ran)} runs, ${formatCost(status.cost_usd)}` : "nothing had new input"}.
                    {status.interval ? ` The watcher looks again every ${formatSeconds(status.interval)}.` : ""}
                  </>
                ) : lastRound ? (
                  <>
                    Last round with a run: started by <span className="font-mono">{lastRound.source}</span>, ended {formatDateTime(lastRound.finished_at)}, {formatInt(lastRound.runs)} runs, {formatCost(lastRound.cost_usd)}.
                  </>
                ) : (
                  "No round was followed yet. The next checky run or checky watch shows up here while it works."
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
              {canRun ? <RunNow repo={repo} started={started} budget={liveBudget} /> : null}
            </div>
          </div>
        )}
      </Card>

      <Panel
        title="Pipeline"
        description="every thinker by level, with the state of its last attempt"
        info="Thinkers do not know each other: each reads note kinds from the board and writes others. An edge leads from a thinker that writes a kind to one that reads it. Point at a thinker to see who feeds it and who reads from it, and click it to see its runs. The picture is drawn from the catalogue in the export, so a new thinker appears by itself."
      >
        <div className="max-md:hidden">
          <PipelineCanvas states={states} sources={sources} levels={levels} overlay={overlay} running={running} selected={selected} onSelect={setSelected} />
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
                        className={cn("flex w-full items-center justify-between gap-3 rounded-lg border border-border bg-card px-2.5 py-2 text-left", running?.thinker === state.thinker.id && "border-primary ring-2 ring-primary/40")}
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
