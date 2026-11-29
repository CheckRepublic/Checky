"use client";

import { useEffect, useRef, type RefObject } from "react";

import { ChatField, ChatPanel, Chips, type ChatPanelProps } from "./ChatPanel";
import type { BubbleChip } from "./types";

export type { BubbleField } from "./ChatPanel";

/** The dialog element of the full bubble, for aria-controls of Checky's button. */
export const BUBBLE_ID = "checky-bubble";

interface CheckyBubbleProps extends Omit<ChatPanelProps, "variant" | "boardAnswer"> {
  /** The companion places the bubble through this element. */
  bubbleRef: RefObject<HTMLDivElement | null>;
  /** A stop of the tour or its end: its own line and chips instead of the chat. */
  scene: { text: string; mark?: string; chips: readonly BubbleChip[] } | null;
}

/**
 * Checky's full bubble: the chat with him (ChatPanel), or one scene of the tour. Once an answer is on his
 * board, the chat moves into his desk (CheckyDesk.tsx, docs/adr/0315) and the bubble closes.
 */
export function CheckyBubble({ bubbleRef, scene, ...chat }: CheckyBubbleProps) {
  return (
    <div ref={bubbleRef} id={BUBBLE_ID} role="dialog" aria-label="Chat with Checky" data-checky-chat="" className="checky-bubble checky-full text-left">
      {scene ? <Scene scene={scene} focus={chat.focus} field={chat.field} /> : <ChatPanel variant="bubble" {...chat} />}
    </div>
  );
}

/** A stop of the tour: its line, its mark and its chips. The end of the tour also has the field. */
function Scene({ scene, focus, field }: { scene: NonNullable<CheckyBubbleProps["scene"]>; focus: boolean; field: ChatPanelProps["field"] }) {
  const rootRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // The companion mounts a new bubble for every opening, so this runs once per opening: to the field, else
  // to the first chip. A new line of the same stop (sceneLine) keeps the focus where it is.
  useEffect(() => {
    if (!focus) return;
    const first = inputRef.current ?? rootRef.current?.querySelector<HTMLElement>("button");
    first?.focus({ preventScroll: true });
  }, [focus]);

  return (
    <div ref={rootRef} className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <p className="text-[15px] leading-snug font-semibold text-foreground [overflow-wrap:anywhere]">{scene.text}</p>
        {scene.mark ? <p className="text-xs text-muted-foreground">{scene.mark}</p> : null}
      </div>
      <Chips chips={scene.chips} />
      {field ? <ChatField field={field} inputRef={inputRef} /> : null}
    </div>
  );
}
