"use client";

import { SearchIcon } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useActionState, useState, type KeyboardEvent } from "react";

import { Mascot } from "@/components/Mascot";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ASK_TIMEOUT_SECONDS, MAX_QUESTION_LENGTH } from "@/lib/askLimits";
import { formatCost, formatInt } from "@/lib/format";
import { PERSONA_PARAM, parsePersona, personaInfo } from "@/lib/persona";
import { cn } from "@/lib/utils";

import { askQuestion, type AskState } from "./actions";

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
    <form action={action} className="flex max-w-[860px] flex-col gap-2">
      <label htmlFor="question" className="sr-only">
        Question as {personaInfo(persona).label}
      </label>
      {/* The yellow edge is the focus mark of the whole field, so the textarea itself drops its own ring. */}
      <div
        className={cn(
          // Half the one-line height: a true pill for one line that stays evenly rounded once the textarea grows.
          "flex items-end gap-2.5 rounded-[29px] border-[3px] border-cta bg-card py-1 pr-1.5 pl-5 transition-shadow focus-within:shadow-md",
          pending && "bg-muted",
        )}
      >
        <SearchIcon className="mb-3.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        <textarea
          id="question"
          name="question"
          className="field-sizing-content max-h-60 min-h-11 min-w-0 flex-1 resize-none bg-transparent py-2 text-base leading-normal text-foreground outline-none placeholder:text-muted-foreground disabled:text-muted-foreground"
          rows={1}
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
        <Button type="submit" size="lg" className="mb-0.5 min-w-24" disabled={pending || text.trim().length === 0}>
          {pending ? "Asking" : "Ask"}
        </Button>
      </div>
      {canSave ? (
        <label className="flex items-center gap-2 px-5 text-xs text-muted-foreground">
          <input type="checkbox" name="save" value="1" disabled={pending} className="size-3.5 accent-primary" />
          Save this question, so every login sees it and its answer
        </label>
      ) : null}
      <p id="question-hint" className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-5 text-xs text-muted-foreground">
        {pending ? (
          <span className="inline-flex items-center gap-1.5">
            <Mascot mood="thinking" size={28} />
            The command is running. It may take up to {ASK_TIMEOUT_SECONDS} seconds.
          </span>
        ) : (
          <span>Enter sends the question, Shift+Enter adds a line.</span>
        )}
        <span className={cn("tabular-nums", left < 40 && "text-destructive")}>{left} characters left</span>
      </p>
      {state.error && !pending ? (
        <Alert variant="destructive" className="mt-1 flex items-start gap-3 [overflow-wrap:anywhere]">
          <Mascot mood="oops" size={40} />
          <div className="flex min-w-0 flex-col gap-1">
            <AlertTitle className="text-destructive">No answer</AlertTitle>
            <AlertDescription className="flex flex-col gap-1 text-foreground">
              <span>{state.error}</span>
              {state.usage && state.usage.input_tokens + state.usage.output_tokens > 0 ? (
                <span className="text-xs text-muted-foreground tabular-nums">
                  The whole ask run used {formatInt(state.usage.input_tokens)} input and {formatInt(state.usage.output_tokens)} output tokens, {formatCost(state.usage.cost_usd)}. It may have rebuilt earlier answers.
                </span>
              ) : null}
              <span className="text-[13px] text-muted-foreground">Earlier answers below can still be read.</span>
            </AlertDescription>
          </div>
        </Alert>
      ) : null}
    </form>
  );
}
