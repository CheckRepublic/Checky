"use client";

import { ArrowUpIcon, PanelRightOpenIcon, RotateCwIcon, XIcon } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, type FormEvent, type RefObject } from "react";

import { Button } from "@/components/ui/button";
import { MAX_QUESTION_LENGTH } from "@/lib/askLimits";
import { SHOW_BOARD, TRY_AGAIN, TRY_FULL } from "@/lib/checkyLines";
import { DEFAULT_MASCOT_VARIANT, mascotSrc } from "@/lib/mascot";

import "./chat.css";
import type { BubbleChip } from "./types";
import type { ChatMessage } from "./useCheckyChat";

/** The dialog element of the full bubble, for aria-controls of Checky's button. */
export const BUBBLE_ID = "checky-bubble";

const FACE = mascotSrc(DEFAULT_MASCOT_VARIANT, "calm", true);

export interface BubbleField {
  value: string;
  placeholder: string;
  /** Name of the field for screen readers. */
  label: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  /** He thinks: the field and the send button wait (one question at a time). */
  disabled: boolean;
  /** The box the next question is about, shown as a chip above the field. */
  about: { title: string; onRemove: () => void } | null;
}

interface CheckyBubbleProps {
  /** The companion places the bubble through this element. */
  bubbleRef: RefObject<HTMLDivElement | null>;
  /** A stop of the tour or its end: its own line and chips instead of the chat. */
  scene: { text: string; mark?: string; chips: readonly BubbleChip[] } | null;
  /** His line on top of an empty chat (the line of the page). */
  intro: string;
  introMark?: string;
  messages: readonly ChatMessage[];
  /** The changing line while he thinks, or null. */
  thinkingLine: string | null;
  seconds: number | null;
  /** Chips under his last message: the questions about a box. */
  suggestions: readonly BubbleChip[];
  /** Chips above the field while the chat is empty (saved questions, the tour, all questions). */
  chips: readonly BubbleChip[];
  onShowBoard: (message: ChatMessage) => void;
  /** Asks the question of a quick answer once more, the full way (docs/adr/0310). */
  onRetry: (message: ChatMessage) => void;
  /** Empties the chat, so the chips are back. null: nothing to clear. */
  onClear: (() => void) | null;
  /** null: no question field (no right to ask, the start page, a scene without one). */
  field: BubbleField | null;
  /** Moves the focus into the bubble when it opens: to the field, else to the first chip. */
  focus: boolean;
}

function Face() {
  // A plain img, as in Mascot: the drawings are static files.
  // eslint-disable-next-line @next/next/no-img-element
  return <img className="checky-chat-face" src={FACE} alt="" width={28} height={28} draggable={false} />;
}

function Chips({ chips }: { chips: readonly BubbleChip[] }) {
  if (chips.length === 0) return null;
  return (
    <div className="flex flex-wrap gap-1.5">
      {chips.map((chip) => (
        <Button key={chip.id} type="button" variant="secondary" size="sm" className="max-w-full" title={chip.title} onClick={chip.run}>
          <span className="truncate">{chip.label}</span>
        </Button>
      ))}
    </div>
  );
}

interface MessageProps {
  message: ChatMessage;
  onShowBoard: (message: ChatMessage) => void;
  /** Set for the last message while he does not think: its "Try the full answer" chip. */
  onRetry?: (message: ChatMessage) => void;
}

function Message({ message, onShowBoard, onRetry }: MessageProps) {
  if (message.from === "you") {
    return (
      <li className="checky-chat-you">
        {message.about ? <span className="checky-chat-tag">About: {message.about}</span> : null}
        <p className="checky-chat-text">{message.text}</p>
      </li>
    );
  }
  return (
    <li className="checky-chat-checky">
      <Face />
      <div className="flex min-w-0 flex-col items-start gap-1">
        <p className={message.error ? "checky-chat-text checky-chat-error" : "checky-chat-text"}>{message.text}</p>
        {message.mark ? <p className="text-xs text-muted-foreground">{message.mark}</p> : null}
        {message.answerId ? (
          <Button type="button" variant="secondary" size="xs" onClick={() => onShowBoard(message)} title={message.title}>
            <PanelRightOpenIcon aria-hidden="true" />
            {SHOW_BOARD}
          </Button>
        ) : null}
        {message.retry && onRetry ? (
          <Button type="button" variant="secondary" size="xs" onClick={() => onRetry(message)} title={message.retry}>
            <RotateCwIcon aria-hidden="true" />
            {message.sorry ? TRY_AGAIN : TRY_FULL}
          </Button>
        ) : null}
      </div>
    </li>
  );
}

/** Checky's full bubble: the chat with him, or one scene of the tour. The field sits at the bottom. */
export function CheckyBubble(props: CheckyBubbleProps) {
  const { bubbleRef, scene, intro, introMark, messages, thinkingLine, seconds, suggestions, chips, onShowBoard, onRetry, onClear, field, focus } = props;
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // The companion mounts a new bubble for every opening, so this runs once per opening.
  useEffect(() => {
    if (!focus) return;
    const first = inputRef.current ?? bubbleRef.current?.querySelector<HTMLElement>("button");
    // The bubble is placed next to Checky already; a scroll to the focus would move the page under it.
    first?.focus({ preventScroll: true });
  }, [focus, bubbleRef]);

  // The newest line is at the bottom, so the list follows it.
  const last = messages.at(-1)?.id;
  useLayoutEffect(() => {
    const scroll = scrollRef.current;
    if (scroll) scroll.scrollTop = scroll.scrollHeight;
  }, [last, thinkingLine, suggestions.length]);

  // A disabled field loses the focus to the page. When he is done, the user types on where he was.
  const disabled = field?.disabled === true;
  const wasDisabled = useRef(disabled);
  useEffect(() => {
    const was = wasDisabled.current;
    wasDisabled.current = disabled;
    if (disabled || !was) return;
    const active = document.activeElement;
    if (active === null || active === document.body) inputRef.current?.focus({ preventScroll: true });
  }, [disabled]);

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (field && !field.disabled) field.onSubmit();
  };

  const empty = messages.length === 0;

  return (
    <div ref={bubbleRef} id={BUBBLE_ID} role="dialog" aria-label="Chat with Checky" data-checky-chat="" className="checky-bubble checky-full checky-chat text-left">
      {scene ? (
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-1">
            <p className="text-[15px] leading-snug font-semibold text-foreground [overflow-wrap:anywhere]">{scene.text}</p>
            {scene.mark ? <p className="text-xs text-muted-foreground">{scene.mark}</p> : null}
          </div>
          <Chips chips={scene.chips} />
        </div>
      ) : (
        <>
          {onClear && !empty ? (
            <div className="flex justify-end">
              <button type="button" className="checky-chat-clear" onClick={onClear} disabled={disabled}>
                Start over
              </button>
            </div>
          ) : null}
          <div ref={scrollRef} className="checky-chat-scroll">
            <ol className="checky-chat-log" role="log" aria-label="Conversation with Checky">
              {empty && intro ? <Message message={{ id: 0, from: "checky", text: intro, mark: introMark }} onShowBoard={onShowBoard} /> : null}
              {messages.map((message) => (
                <Message
                  key={message.id}
                  message={message}
                  onShowBoard={onShowBoard}
                  onRetry={message.id === last && thinkingLine === null && field !== null && !field.disabled ? onRetry : undefined}
                />
              ))}
            </ol>
            {thinkingLine !== null ? (
              <div className="checky-chat-checky checky-chat-thinking">
                <Face />
                <p className="checky-chat-text text-muted-foreground" aria-hidden="true">
                  <span className="checky-chat-dots">
                    <span />
                    <span />
                    <span />
                  </span>
                  {thinkingLine}
                  {seconds !== null ? <span className="ml-1.5 tabular-nums">{seconds} s</span> : null}
                </p>
                <span className="sr-only" role="status">
                  Checky is thinking.
                </span>
              </div>
            ) : null}
            {suggestions.length > 0 && thinkingLine === null ? (
              <div className="pl-9">
                <Chips chips={suggestions} />
              </div>
            ) : null}
          </div>
          {empty ? <Chips chips={chips} /> : null}
        </>
      )}

      {field ? (
        <div className="flex flex-col gap-1.5">
          {field.about ? (
            <span className="checky-chat-about">
              <span className="truncate">About: {field.about.title}</span>
              <button type="button" aria-label={`Not about ${field.about.title}`} onClick={field.about.onRemove} disabled={field.disabled}>
                <XIcon aria-hidden="true" className="size-3.5" />
              </button>
            </span>
          ) : null}
          {/* The yellow edge is the focus mark of the whole field, as on the Ask page. */}
          <form
            onSubmit={submit}
            aria-busy={field.disabled}
            className="flex items-center gap-1.5 rounded-full border-[3px] border-cta bg-card py-0.5 pr-1 pl-4 transition-shadow focus-within:shadow-md"
          >
            <input
              ref={inputRef}
              type="text"
              name="question"
              className="h-9 min-w-0 flex-1 bg-transparent text-base text-foreground outline-none placeholder:text-muted-foreground disabled:opacity-60"
              value={field.value}
              onChange={(event) => field.onChange(event.target.value)}
              placeholder={field.placeholder}
              aria-label={field.label}
              maxLength={MAX_QUESTION_LENGTH}
              autoComplete="off"
              enterKeyHint="send"
              disabled={field.disabled}
            />
            <Button type="submit" size="icon-sm" aria-label="Ask" disabled={field.disabled || field.value.trim().length === 0}>
              <ArrowUpIcon aria-hidden="true" />
            </Button>
          </form>
        </div>
      ) : null}
    </div>
  );
}
