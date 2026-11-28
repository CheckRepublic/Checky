"use client";

import { useActionState, useEffect, useRef } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { reviewDecision, type ReviewState } from "@/lib/reviewAction";

const INITIAL: ReviewState = { error: null, done: null };
const NAME_KEY = "checky.reviewer";

interface ReviewFormProps {
  repo: string;
  adrId: string;
  /** The decision has a verdict in force: the form then offers to take it back. */
  reviewed: boolean;
  /** A rejected decision: it can be confirmed, or the verdict taken back. */
  rejected?: boolean;
}

/**
 * The verdict of a human on one derived decision. Two fields: the name, which the browser remembers, and
 * one optional note. Confirm with a note is a correction: the note is the reason in the words of the
 * reviewer. Reject with a note keeps it as the comment. "Not architecture" is a rejection with a ground: the
 * choice is real, and it is a feature or product decision.
 */
export function ReviewForm({ repo, adrId, reviewed, rejected = false }: ReviewFormProps) {
  const [state, action, pending] = useActionState(reviewDecision.bind(null, repo, adrId), INITIAL);
  const name = useRef<HTMLInputElement>(null);
  useEffect(() => {
    // the name typed for the last verdict, so a reviewer gives it once
    const known = window.localStorage.getItem(NAME_KEY);
    if (known && name.current && !name.current.value) name.current.value = known;
  }, []);
  const remember = () => {
    if (name.current?.value.trim()) window.localStorage.setItem(NAME_KEY, name.current.value.trim());
  };
  return (
    <form action={action} onSubmit={remember} className="flex flex-wrap items-center gap-2 text-[13px]">
      <Input ref={name} name="reviewer" required maxLength={80} disabled={pending} autoComplete="name" placeholder="Your name" aria-label="Your name" className="h-8 w-40 min-w-28 flex-none" />
      <Input
        name="note"
        maxLength={2000}
        disabled={pending}
        placeholder={rejected ? "Why it holds after all (optional)" : "The reason as you know it, or why you reject (optional)"}
        aria-label="Reason or comment, optional"
        className="h-8 min-w-0 flex-1 basis-64"
      />
      <Button type="submit" size="sm" name="verdict" value="confirmed" disabled={pending}>
        Confirm
      </Button>
      {rejected ? null : (
        <>
          <Button type="submit" size="sm" variant="secondary" name="verdict" value="rejected" disabled={pending}>
            Reject
          </Button>
          <Button
            type="submit"
            size="sm"
            variant="secondary"
            name="verdict"
            value="not_architecture"
            disabled={pending}
            title="Reject it because the choice is a feature or product decision, not an architecture topic. The page counts these."
          >
            Not architecture
          </Button>
        </>
      )}
      {reviewed ? (
        <Button type="submit" size="sm" variant="ghost" name="verdict" value="withdrawn" disabled={pending}>
          Take back
        </Button>
      ) : null}
      {pending ? (
        <p className="m-0 basis-full text-xs text-muted-foreground" role="status">
          Applying the verdict. The analysis that depends on decisions runs again, this can take a few minutes.
        </p>
      ) : null}
      {state.running && !pending ? (
        <p className="m-0 basis-full text-xs text-muted-foreground" role="status">
          <b>The verdict is being applied.</b> The analysis behind the decisions is still running. Reload the page in a few minutes.
        </p>
      ) : null}
      {state.error && !pending ? (
        <p className="m-0 basis-full rounded-r border-l-[3px] border-destructive bg-muted px-2.5 py-2" role="alert">
          <b>Not applied.</b> {state.error}
        </p>
      ) : null}
    </form>
  );
}
