"use client";

import { ArrowUpIcon } from "lucide-react";
import { useEffect, type FormEvent, type RefObject } from "react";

import { Button } from "@/components/ui/button";
import { MAX_QUESTION_LENGTH } from "@/lib/askLimits";

import type { BubbleChip } from "./types";

/** The dialog element of the full bubble, for aria-controls of Checky's button. */
export const BUBBLE_ID = "checky-bubble";

export interface BubbleField {
  value: string;
  placeholder: string;
  /** Name of the field for screen readers. */
  label: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
}

interface CheckyBubbleProps {
  /** The companion places the bubble through this element. */
  bubbleRef: RefObject<HTMLDivElement | null>;
  line: string;
  /** Seconds since a question started, shown next to the line while it runs. */
  seconds?: number | null;
  /** Why a question failed, under the line. */
  error?: string | null;
  /** How Checky knows what he says. */
  mark?: string;
  chips: readonly BubbleChip[];
  /** null: no question field (no right to ask, the start page, a scene without one). */
  field: BubbleField | null;
  /** Moves the focus into the bubble when it opens: to the field, else to the first chip. */
  focus: boolean;
}

/** Checky's full bubble: one line, an optional mark, chips, and the question field. */
export function CheckyBubble({ bubbleRef, line, seconds = null, error = null, mark, chips, field, focus }: CheckyBubbleProps) {
  // The companion mounts a new bubble for every opening, so this runs once per opening.
  useEffect(() => {
    if (!focus) return;
    const first = bubbleRef.current?.querySelector<HTMLElement>("input") ?? bubbleRef.current?.querySelector<HTMLElement>("button");
    // The bubble is placed next to Checky already; a scroll to the focus would move the page under it.
    first?.focus({ preventScroll: true });
  }, [focus, bubbleRef]);

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    field?.onSubmit();
  };

  return (
    <div
      ref={bubbleRef}
      id={BUBBLE_ID}
      role="dialog"
      aria-label="Checky"
      className="checky-bubble checky-full flex flex-col gap-3 text-left"
    >
      <div className="flex flex-col gap-1">
        <p className="text-[15px] leading-snug font-semibold text-foreground [overflow-wrap:anywhere]">
          {line}
          {seconds !== null ? <span className="ml-2 font-normal text-muted-foreground tabular-nums">{seconds} s</span> : null}
        </p>
        {error ? <p className="text-[13px] leading-snug text-destructive [overflow-wrap:anywhere]">{error}</p> : null}
        {mark ? <p className="text-xs text-muted-foreground">{mark}</p> : null}
      </div>

      {chips.length > 0 ? (
        <div className="flex flex-wrap gap-1.5">
          {chips.map((chip) => (
            <Button key={chip.id} type="button" variant="secondary" size="sm" className="max-w-full" title={chip.title} onClick={chip.run}>
              <span className="truncate">{chip.label}</span>
            </Button>
          ))}
        </div>
      ) : null}

      {field ? (
        // The yellow edge is the focus mark of the whole field, as on the Ask page.
        <form onSubmit={submit} className="flex items-center gap-1.5 rounded-full border-[3px] border-cta bg-card py-0.5 pr-1 pl-4 transition-shadow focus-within:shadow-md">
          <input
            type="text"
            name="question"
            className="h-9 min-w-0 flex-1 bg-transparent text-base text-foreground outline-none placeholder:text-muted-foreground"
            value={field.value}
            onChange={(event) => field.onChange(event.target.value)}
            placeholder={field.placeholder}
            aria-label={field.label}
            maxLength={MAX_QUESTION_LENGTH}
            autoComplete="off"
            enterKeyHint="send"
          />
          <Button type="submit" size="icon-sm" aria-label="Ask" disabled={field.value.trim().length === 0}>
            <ArrowUpIcon aria-hidden="true" />
          </Button>
        </form>
      ) : null}
    </div>
  );
}
