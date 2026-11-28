"use client";

import { useActionState, useEffect, useRef } from "react";

import { reviewDecision, type ReviewState } from "@/lib/reviewAction";

import styles from "./ReviewForm.module.css";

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
 * reviewer. Reject with a note keeps it as the comment.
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
    <form action={action} onSubmit={remember} className={styles.form}>
      <input ref={name} name="reviewer" required maxLength={80} disabled={pending} autoComplete="name" placeholder="Your name" aria-label="Your name" className={styles.name} />
      <input
        name="note"
        maxLength={2000}
        disabled={pending}
        placeholder={rejected ? "Why it holds after all (optional)" : "The reason as you know it, or why you reject (optional)"}
        aria-label="Reason or comment, optional"
        className={styles.note}
      />
      <button type="submit" name="verdict" value="confirmed" disabled={pending}>
        Confirm
      </button>
      {rejected ? null : (
        <button type="submit" name="verdict" value="rejected" disabled={pending} className={styles.reject}>
          Reject
        </button>
      )}
      {reviewed ? (
        <button type="submit" name="verdict" value="withdrawn" disabled={pending} className={styles.quiet}>
          Take back
        </button>
      ) : null}
      {pending ? (
        <p className={styles.hint} role="status">
          Applying the verdict. The analysis that depends on decisions runs again, this can take a few minutes.
        </p>
      ) : null}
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
  );
}
