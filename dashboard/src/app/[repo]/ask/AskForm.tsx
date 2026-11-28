"use client";

import { useSearchParams } from "next/navigation";
import { useActionState, useState, type KeyboardEvent } from "react";

import { Mascot } from "@/components/Mascot";
import { ASK_TIMEOUT_SECONDS, MAX_QUESTION_LENGTH } from "@/lib/askLimits";
import { formatCost, formatInt } from "@/lib/format";
import { PERSONA_PARAM, parsePersona, personaInfo } from "@/lib/persona";

import { askQuestion, type AskState } from "./actions";
import styles from "./page.module.css";

const INITIAL: AskState = { error: null, text: "", usage: null };

/** The question field. The persona comes from the search param and goes along as a hidden field. */
/** `canSave`: an admin may mark the question as saved, so every login sees it and its answer. */
export function AskForm({ repo, canSave = false }: { repo: string; canSave?: boolean }) {
  const persona = parsePersona(useSearchParams().get(PERSONA_PARAM));
  const [state, action, pending] = useActionState(askQuestion.bind(null, repo), INITIAL);
  const [text, setText] = useState("");
  const left = MAX_QUESTION_LENGTH - text.length;

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  };

  return (
    <form action={action} className={styles.form}>
      <label htmlFor="question" className={styles.label}>
        Question as {personaInfo(persona).label}
      </label>
      <div className={styles.field}>
        <textarea
          id="question"
          name="question"
          className={styles.input}
          rows={2}
          maxLength={MAX_QUESTION_LENGTH}
          required
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
          placeholder="For example: which module should we untangle first?"
          aria-describedby="question-hint"
          disabled={pending}
        />
        <input type="hidden" name="persona" value={persona} />
        {canSave ? (
          <label className={styles.hint}>
            <input type="checkbox" name="save" value="1" disabled={pending} /> saved: everyone sees it
          </label>
        ) : null}
        <button type="submit" className={styles.submit} disabled={pending || text.trim().length === 0}>
          {pending ? "Asking" : "Ask"}
        </button>
      </div>
      <p id="question-hint" className={styles.hint}>
        {pending ? (
          <span className={styles.running}>
            <Mascot mood="thinking" size={28} />
            The command is running. It may take up to {ASK_TIMEOUT_SECONDS} seconds.
          </span>
        ) : (
          <span>Enter sends the question.</span>
        )}
        <span className={left < 40 ? styles.low : undefined}>{left} characters left</span>
      </p>
      {state.error && !pending ? (
        <div className={styles.error} role="alert">
          <Mascot mood="oops" size={40} />
          <div className={styles.errorText}>
            <b>No answer</b>
            <span>{state.error}</span>
            {state.usage && state.usage.input_tokens + state.usage.output_tokens > 0 ? (
              <span className={styles.errorUsage}>
                The whole ask run used {formatInt(state.usage.input_tokens)} input and {formatInt(state.usage.output_tokens)} output tokens, {formatCost(state.usage.cost_usd)}. It may have rebuilt earlier answers.
              </span>
            ) : null}
            <span className={styles.errorNext}>Earlier answers below can still be read.</span>
          </div>
        </div>
      ) : null}
    </form>
  );
}
