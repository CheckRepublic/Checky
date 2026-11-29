"use client";

import { RotateCcw, SkipForward } from "lucide-react";
import { useState, useTransition } from "react";

import { Panel } from "@/components/Panel";
import { Button } from "@/components/ui/button";
import { demoReset, demoStep, type RunNowState } from "@/lib/runNowAction";

import { useLive } from "./LiveContext";

const QUESTION = {
  step: "Take the next real commit and run one round? The models are asked again for the new head: about 1.50 USD on Artemis.",
  reset: "Put the demo ten commits back and run one round? The models are asked again for that head: about 1.50 USD on Artemis.",
} as const;

/** For admins of a demo: one real commit forward, or the demo back to its start (docs/adr/0315). */
export function DemoPanel({ repo }: { repo: string }) {
  const live = useLive();
  const busy = live.running || live.command?.ended_at === null;
  // what waits for a second click
  const [asking, setAsking] = useState<keyof typeof QUESTION | null>(null);
  const [state, setState] = useState<RunNowState>({ error: null, started: false });
  const [pending, startTransition] = useTransition();

  const run = (action: () => Promise<RunNowState>) =>
    startTransition(async () => {
      setState(await action());
      setAsking(null);
    });

  return (
    <Panel
      id="demo"
      title="Demo"
      description="for admins"
      info="This repository is a demo. Its head is a local branch that moves along the real history: Next commit takes the next commit of the upstream, and the analysis follows it in one round with the real models. Reset the demo puts the branch ten commits back."
    >
      <div className="flex flex-col gap-3 text-[13px]">
        {asking ? (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-muted-foreground">{QUESTION[asking]}</span>
            <Button type="button" size="sm" disabled={busy || pending} onClick={() => run(() => (asking === "step" ? demoStep(repo) : demoReset(repo)))}>
              {pending ? "Starting" : asking === "step" ? "Take the next commit" : "Reset now"}
            </Button>
            <Button type="button" size="sm" variant="ghost" disabled={pending} onClick={() => setAsking(null)}>
              Cancel
            </Button>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" size="sm" disabled={busy} onClick={() => setAsking("step")}>
              <SkipForward aria-hidden="true" />
              Next commit
            </Button>
            <Button type="button" size="sm" variant="secondary" disabled={busy} onClick={() => setAsking("reset")}>
              <RotateCcw aria-hidden="true" />
              Reset the demo
            </Button>
          </div>
        )}
        <p className="m-0 text-muted-foreground">
          {busy
            ? "A round runs now. The strip at the top follows it."
            : "Next commit takes one real commit of the history. The models are asked again for the new head, which costs money (about 1.50 USD on Artemis), and the pipeline shows what changes."}
        </p>
        {state.error ? (
          <p className="m-0 text-destructive" role="alert">
            {state.error}
          </p>
        ) : null}
      </div>
    </Panel>
  );
}
