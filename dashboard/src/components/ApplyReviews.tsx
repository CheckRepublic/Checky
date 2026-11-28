"use client";

import { useActionState } from "react";

import { Button } from "@/components/ui/button";
import { applyReviews, type ApplyReviewsState } from "@/lib/applyReviewsAction";

/** The button that lets the analysis follow the verdicts that wait, and what it says after the click. */
export function ApplyReviews({ repo, running }: { repo: string; running: boolean }) {
  const [state, action, pending] = useActionState(applyReviews.bind(null, repo), { error: null, started: running } as ApplyReviewsState);
  if (state.started && !state.error) {
    return (
      <p className="m-0 text-[13px] text-muted-foreground" role="status">
        The analysis is following the verdicts now. This takes a few minutes. The page shows the result when it is done.
      </p>
    );
  }
  return (
    <form action={action} className="flex flex-wrap items-center gap-2">
      <Button type="submit" size="sm" disabled={pending}>
        {pending ? "Starting" : "Apply now"}
      </Button>
      {state.error ? (
        <span className="text-[13px] text-destructive" role="alert">
          {state.error}
        </span>
      ) : null}
    </form>
  );
}
