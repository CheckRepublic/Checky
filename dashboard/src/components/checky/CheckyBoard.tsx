"use client";

import { XIcon } from "lucide-react";
import { useEffect, useId, useLayoutEffect, useRef, type ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { Button } from "@/components/ui/button";

import "./board.css";

interface CheckyBoardProps {
  open: boolean;
  title: string;
  /** The answer on the Ask page; null while there is none yet. */
  href: string | null;
  /** He is drawing the answer: the board shows its outline, not the last view. */
  busy: boolean;
  onClose: () => void;
  /** The answer view, rendered on the server (askChecky in app/[repo]/ask/checkyActions.ts). */
  children: ReactNode;
}

/** The top of the board: under the top bar while it is in view, else the top of the window. */
function topOf(): number {
  const bar = document.querySelector("header");
  return bar ? Math.max(0, Math.round(bar.getBoundingClientRect().bottom)) : 0;
}

/**
 * Checky's board (docs/adr/0284): the answer view as a large panel over the current page, beside him.
 * Not modal: the page stays usable, so he can walk to a box and show it while the board is open.
 */
export function CheckyBoard({ open, title, href, busy, onClose, children }: CheckyBoardProps) {
  const ref = useRef<HTMLElement>(null);
  const opener = useRef<Element | null>(null);
  const closeRef = useRef(onClose);
  const titleId = useId();

  useEffect(() => {
    closeRef.current = onClose;
  }, [onClose]);

  // The board follows the top bar out of view, so it never covers the bar and Checky's seat beside the logo.
  useLayoutEffect(() => {
    const board = ref.current;
    if (!open || !board) return;
    let frame = 0;
    const place = () => {
      frame = 0;
      board.style.setProperty("--checky-board-top", `${topOf()}px`);
    };
    const later = () => {
      if (!frame) frame = requestAnimationFrame(place);
    };
    place();
    window.addEventListener("scroll", later, { passive: true });
    window.addEventListener("resize", later);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", later);
      window.removeEventListener("resize", later);
    };
  }, [open]);

  // Opened from the page, the focus moves to the board; from his chat it stays in the chat, so the next
  // question can be typed at once. On close it goes back to where it was, if it was in the board.
  useEffect(() => {
    const board = ref.current;
    if (!board) return;
    if (open) {
      opener.current = document.activeElement;
      if (!document.activeElement?.closest(".checky-figure")) board.focus({ preventScroll: true });
      return;
    }
    if (board.contains(document.activeElement)) {
      const back = opener.current;
      if (back instanceof HTMLElement && back.isConnected) back.focus({ preventScroll: true });
      else (document.activeElement as HTMLElement | null)?.blur();
    }
  }, [open]);

  // Escape closes the board. While his chat is open, the companion's own Escape closes the board first and
  // the chat on the next one; closing here as well would let that handler see a closed board and close both.
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      if (document.querySelector("[data-checky-chat]")) return;
      closeRef.current();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <section
      ref={ref}
      className="checky-board"
      data-checky-board=""
      data-open={open ? "" : undefined}
      role="dialog"
      aria-modal="false"
      aria-labelledby={titleId}
      aria-busy={busy}
      tabIndex={-1}
      inert={!open}
    >
      <header className="checky-board__head">
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <p className="checky-board__eyebrow">Checky&apos;s board</p>
          <h2 id={titleId} className="checky-board__title text-lg leading-snug font-semibold [overflow-wrap:anywhere]" title={title || undefined}>
            {title || (busy ? "Drawing your answer..." : "Checky's board")}
          </h2>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {href && !busy ? (
            <AppLink href={href} onClick={() => onClose()} className="checky-board__page">
              Open as page
            </AppLink>
          ) : null}
          <Button type="button" variant="ghost" size="icon-sm" aria-label="Close the board" title="Close" onClick={() => onClose()}>
            <XIcon aria-hidden="true" />
          </Button>
        </div>
      </header>
      <div className="checky-board__body">
        {busy ? (
          <div className="checky-board__sketch" role="status">
            <span className="sr-only">Checky is drawing the answer.</span>
            <div className="checky-board__bone" data-shape="callout" />
            <div className="checky-board__bone" data-shape="line" />
            <div className="checky-board__bone" data-shape="short" />
            <div className="checky-board__bone" data-shape="chart" />
            <div className="checky-board__bone" data-shape="table" />
          </div>
        ) : (
          children
        )}
      </div>
    </section>
  );
}
