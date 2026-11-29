"use client";

import { useActionState, useState } from "react";

import { Button } from "@/components/ui/button";
import { applyReviews, type ApplyReviewsState } from "@/lib/applyReviewsAction";

/** The button that lets the analysis follow the verdicts that wait, and what it says after the click. */
export function ApplyReviews({ repo, running }: { repo: string; running: boolean }) {
  const [state, action, pending] = useActionState(applyReviews.bind(null, repo), { error: null, started: running } as ApplyReviewsState);
  const [asking, setAsking] = useState(false);
  if (state.started && !state.error) {
    return (
      <p className="m-0 text-[13px] text-muted-foreground" role="status">
        The analysis is following the verdicts now. This takes a few minutes. The page shows the result when it is done.
      </p>
    );
  }
  if (!asking) {
    return (
      <span className="flex flex-wrap items-center gap-2">
        <Button type="button" size="sm" onClick={() => setAsking(true)}>
          Apply now
        </Button>
        {state.error ? (
          <span className="text-[13px] text-destructive" role="alert">
            {state.error}
          </span>
        ) : null}
      </span>
    );
  }
  // the follow-up may ask the models about the changes no draft covers yet: new drafts can show new problems
  return (
    <form action={action} className="flex flex-wrap items-center gap-2 text-[13px]">
      <span className="text-muted-foreground">
        Rules, drift verdicts, judgments and topics follow the verdicts, and the decision record asks the models about the changes no draft covers yet. This can take minutes and costs money, within
        the budget of the reviews.
      </span>
      <Button type="submit" size="sm" disabled={pending}>
        {pending ? "Starting" : "Apply the verdicts"}
      </Button>
      <Button type="button" size="sm" variant="ghost" onClick={() => setAsking(false)}>
        Cancel
      </Button>
    </form>
  );
}
