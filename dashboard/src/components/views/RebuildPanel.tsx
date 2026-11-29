"use client";

import { RotateCcw, Trash2 } from "lucide-react";
import { useState, useTransition } from "react";

import { Fold } from "@/components/Fold";
import { Panel } from "@/components/Panel";
import { surfaceInset } from "@/components/surface";
import { subTitle } from "@/components/type";
import { Button } from "@/components/ui/button";
import { formatCost, formatDateTime } from "@/lib/format";
import { rebuildBoard, restoreBoard, type RunNowState } from "@/lib/runNowAction";
import { cn } from "@/lib/utils";

import { useLive } from "./LiveContext";

interface RebuildPanelProps {
  repo: string;
  name: string;
  /** What the board cost so far: a rebuild asks every model again. */
  spent: number;
  backups: { id: string; set_aside_at: string }[];
  /** The last command this page started, with what it printed. null: none yet. */
  last: {
    command: string;
    started_at: string;
    ended_at: string | null;
    code: number | null;
    problem: string | null;
    tail: string;
  } | null;
}

/** For admins: build the board again from nothing, or switch back to a board that was set aside. */
export function RebuildPanel({ repo, name, spent, backups, last: saved }: RebuildPanelProps) {
  const live = useLive();
  // the stream has the newest state of the command; the page data has it from the moment the page was made
  const last = live.command ?? saved;
  const busy = live.running || (last !== null && last.ended_at === null);
  // what waits for a second click: "rebuild", or the id of a backup
  const [asking, setAsking] = useState<string | null>(null);
  const [state, setState] = useState<RunNowState & { what: string }>({
    error: null,
    started: false,
    what: "",
  });
  const [pending, startTransition] = useTransition();

  const run = (what: string, action: () => Promise<RunNowState>) =>
    startTransition(async () => {
      setState({ ...(await action()), what });
      setAsking(null);
    });

  return (
    <Panel
      id="rebuild"
      title="Rebuild from zero"
      description="for admins"
      info="A rebuild sets the board aside: every note, relation and run record. Then every feeder reads its source again, every thinker runs and every model is asked again. The clone, the GitHub cache, the verdicts of reviewers and the usage log stay. Questions that were typed in Checky's chat are on the old board only."
    >
      <div className="flex flex-col gap-4 text-[13px]">
        {state.started && !state.error ? (
          <p className="m-0 text-muted-foreground" role="status">
            {state.what === "rebuild"
              ? "The rebuild has started. The strip at the top follows it, and the pages show the old analysis until the new one is exported."
              : "The switch back has started. The page shows that board after its export, in about a minute."}
          </p>
        ) : null}
        {state.error ? (
          <p className="m-0 text-destructive" role="alert">
            {state.error}
          </p>
        ) : null}

        {asking === "rebuild" ? (
          <div className={cn(surfaceInset, "flex flex-col gap-2 bg-danger-bg")}>
            <p className="m-0">
              Set the board of {name} aside and compute everything again? The board so far cost {formatCost(spent)} at the models, and a rebuild pays for that again, within the budget per day. With a
              long history it takes several rounds. The board that is set aside stays in the list below, and you can switch back to it.
            </p>
            <div className="flex flex-wrap gap-2">
              <Button type="button" size="sm" variant="destructive" disabled={pending} onClick={() => run("rebuild", () => rebuildBoard(repo))}>
                {pending ? "Starting" : "Set aside and rebuild"}
              </Button>
              <Button type="button" size="sm" variant="ghost" disabled={pending} onClick={() => setAsking(null)}>
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-3">
            <Button type="button" size="sm" variant="secondary" onClick={() => setAsking("rebuild")} disabled={busy}>
              <Trash2 aria-hidden="true" />
              Rebuild from zero
            </Button>
            <span className="text-muted-foreground">
              {busy
                ? "A round runs now. Its progress is in the strip at the top. A rebuild can start when it has ended."
                : `Sets aside all that is known about ${name} and computes it again. Nothing is deleted.`}
            </span>
          </div>
        )}

        {last ? (
          <div className="flex flex-col gap-1.5">
            <h3 className={cn("m-0", subTitle)}>Last command started from this page</h3>
            <p className="m-0 flex flex-wrap items-baseline gap-x-2 tabular-nums">
              <span className="font-mono">checky {last.command}</span>
              <span className="text-muted-foreground">started {formatDateTime(last.started_at)}</span>
              {last.ended_at === null ? (
                <span className="text-chart-1">still running</span>
              ) : last.problem ? (
                <span className="text-destructive" role="alert">
                  {last.problem}, {formatDateTime(last.ended_at)}
                </span>
              ) : (
                <span className="text-success">ended well {formatDateTime(last.ended_at)}</span>
              )}
            </p>
            <Fold tone="quiet" open={last.problem !== null} summary="Last lines of output" contentClassName="mt-2">
              <pre className="max-h-80 overflow-auto rounded-lg bg-muted p-3 font-mono text-xs leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">{last.tail || "nothing yet"}</pre>
            </Fold>
          </div>
        ) : null}

        {backups.length > 0 ? (
          <div className="flex flex-col gap-2">
            <h3 className={cn("m-0", subTitle)}>Boards that were set aside</h3>
            <ul className="m-0 flex list-none flex-col divide-y p-0">
              {[...backups].reverse().map((backup) => (
                <li key={backup.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-2">
                  <span className="tabular-nums">
                    set aside {formatDateTime(backup.set_aside_at)} <span className="font-mono text-faint">{backup.id}</span>
                  </span>
                  {asking === backup.id ? (
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="text-muted-foreground">Show this board again? The current one is set aside, not deleted.</span>
                      <Button type="button" size="sm" disabled={pending} onClick={() => run("restore", () => restoreBoard(repo, backup.id))}>
                        {pending ? "Starting" : "Switch back"}
                      </Button>
                      <Button type="button" size="sm" variant="ghost" disabled={pending} onClick={() => setAsking(null)}>
                        Cancel
                      </Button>
                    </span>
                  ) : (
                    <Button type="button" size="sm" variant="ghost" onClick={() => setAsking(backup.id)} disabled={busy}>
                      <RotateCcw aria-hidden="true" />
                      Switch back
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </Panel>
  );
}
