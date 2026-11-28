"use client";

import { useActionState } from "react";

import { reviewDecision, type ReviewState } from "@/lib/reviewAction";

import styles from "./ReviewForm.module.css";

const INITIAL: ReviewState = { error: null, done: null };

interface ReviewFormProps {
  repo: string;
  adrId: string;
  /** The decision has a verdict in force: the form then offers to take it back. */
  reviewed: boolean;
  /** A rejected decision: only taking the verdict back and confirming make sense. */
  rejected?: boolean;
}

/** The verdict of a human on one derived decision: confirm, confirm with a correction, reject, or take it back. */
export function ReviewForm({ repo, adrId, reviewed, rejected = false }: ReviewFormProps) {
  const [state, action, pending] = useActionState(reviewDecision.bind(null, repo, adrId), INITIAL);
  return (
    <details className={styles.review}>
      <summary>{reviewed ? "Change the verdict" : "Review this decision"}</summary>
      <form action={action} className={styles.form}>
        <label>
          <span>Your name</span>
          <input name="reviewer" required maxLength={80} disabled={pending} autoComplete="name" />
        </label>
        <label>
          <span>Comment</span>
          <input name="comment" maxLength={2000} disabled={pending} placeholder="Why, in one sentence" />
        </label>
        {rejected ? null : (
          <>
            <label>
              <span>Reason, in your words</span>
              <textarea name="reason" rows={2} maxLength={2000} disabled={pending} placeholder="Only for a correction: why the team decided this" />
            </label>
            <label>
              <span>Alternatives</span>
              <textarea name="alternatives" rows={2} maxLength={2000} disabled={pending} placeholder="Only for a correction: what else was considered" />
            </label>
          </>
        )}
        <div className={styles.buttons}>
          <button type="submit" name="verdict" value="confirmed" disabled={pending}>
            Confirm
          </button>
          {rejected ? null : (
            <>
              <button type="submit" name="verdict" value="corrected" disabled={pending}>
                Confirm with correction
              </button>
              <button type="submit" name="verdict" value="rejected" disabled={pending} className={styles.reject}>
                Reject
              </button>
            </>
          )}
          {reviewed ? (
            <button type="submit" name="verdict" value="withdrawn" disabled={pending} className={styles.quiet}>
              Take the verdict back
            </button>
          ) : null}
        </div>
        <p className={styles.hint} role="status">
          {pending
            ? "Applying the verdict. Rules, drift verdicts and topics that depend on decisions run again. This can take a few minutes."
            : "A verdict is kept in the review log with your name and the time. It reruns the analysis that depends on decisions, which may call a model."}
        </p>
        {state.running && !pending ? (
          <p className={styles.hint} role="status">
            <b>The verdict is being applied.</b> The analysis behind the decisions is still running. Reload the page in a few minutes.
          </p>
        ) : null}
        {state.error && !pending ? (
          <p className={styles.error} role="alert">
            <b>Not applied.</b> {state.error}
          </p>
        ) : null}
      </form>
    </details>
  );
}
