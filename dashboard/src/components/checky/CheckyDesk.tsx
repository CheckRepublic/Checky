"use client";

import { CheckIcon, LinkIcon, MessagesSquareIcon, XIcon } from "lucide-react";
import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";

import "./desk.css";
import { DeskHistory } from "./DeskHistory";

interface CheckyDeskProps {
  open: boolean;
  repo: string | null;
  /** The display name of the repository, for his line in the header. */
  name: string;
  /** The title of the answer on the board. */
  title: string;
  /** Id of the answer on the board. null: none yet (the desk opened for its history). */
  answerId: string | null;
  /** He is drawing an answer: the board shows its outline, not the last view. */
  busy: boolean;
  /** The question he is answering now, for the heading of the board while he draws. */
  asking: string | null;
  /** Counts the requests to show the answer ("Show the board"): a phone switches to it. */
  reveal: number;
  /** The chat column shows the list of questions, not the chat. */
  history: boolean;
  onHistory: (history: boolean) => void;
  /** An entry of the history: its answer goes on the board. */
  onOpenAnswer: (answerId: string, title: string) => void;
  /** Empties the chat. null: nothing to empty. */
  onClear: (() => void) | null;
  /** He thinks: "Start over" waits. */
  thinking: boolean;
  onClose: () => void;
  /** Where the focus goes on close when the element that had it is gone (Checky's button). */
  fallbackFocus: () => HTMLElement | null;
  /** His seat moved to another element (the phone switched between chat and answer). */
  onSeatMoved: () => void;
  /** The chat (ChatPanel, variant "desk"). */
  chat: ReactNode;
  /** The answer view, rendered on the server (askChecky and openAnswer in app/[repo]/ask/checkyActions.ts). */
  children: ReactNode;
}

type Pane = "chat" | "answer";

/** What can take the focus in the desk, in order. */
const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** The address of the answer on this page: the current page with ?answer=<id>, persona kept, no hash. */
function answerLink(answerId: string): string {
  const url = new URL(window.location.href);
  url.hash = "";
  url.searchParams.delete("desk");
  url.searchParams.set("answer", answerId);
  return url.toString();
}

async function copy(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // No clipboard API (an address without https): the old way, through a selected field.
    const field = document.createElement("textarea");
    field.value = text;
    field.setAttribute("readonly", "");
    field.style.position = "fixed";
    field.style.opacity = "0";
    document.body.appendChild(field);
    field.select();
    const done = document.execCommand("copy");
    field.remove();
    return done;
  }
}

/**
 * Checky's desk (docs/adr/0315): a large sheet from the right over the dimmed page. Left, the chat column
 * with Checky himself large in its header (the companion glides there, it is one Checky); right, the board
 * with the answer view. Modal: the focus stays inside, the page does not scroll, and Escape, the close
 * button or a click on the dimmed page closes it. On a phone it fills the window and a switch shows the
 * chat or the answer.
 */
export function CheckyDesk(props: CheckyDeskProps) {
  const { open, repo, name, title, answerId, busy, asking, reveal, history, onHistory, onOpenAnswer, onClear, thinking, onClose, fallbackFocus, onSeatMoved, chat, children } = props;
  const ref = useRef<HTMLElement>(null);
  const opener = useRef<Element | null>(null);
  const closeRef = useRef(onClose);
  const titleId = useId();
  const [copied, setCopied] = useState(false);
  const [pane, setPane] = useState<Pane>(answerId ? "answer" : "chat");
  const [seen, setSeen] = useState({ answerId, reveal, open });

  useEffect(() => {
    closeRef.current = onClose;
  }, [onClose]);

  // On a phone the answer shows first: when a new one arrives, when the desk opens with one, and on
  // "Show the board". A quick answer in the chat leaves the switch where it is.
  if (seen.answerId !== answerId || seen.reveal !== reveal || seen.open !== open) {
    setSeen({ answerId, reveal, open });
    const arrived = answerId !== null && (answerId !== seen.answerId || reveal !== seen.reveal || (open && !seen.open));
    if (arrived) setPane("answer");
    else if (open && !seen.open) setPane("chat");
  }

  // The seat of the phone bar or of the chat header shows: he goes to the one that does.
  useLayoutEffect(() => {
    if (open) onSeatMoved();
    // onSeatMoved is a method of the stage, stable for the life of the companion.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pane, history]);

  // Open: the page behind is inert and does not scroll, and the focus moves in (to the field, on a phone
  // to the desk itself, so no keyboard covers the answer). Closed: everything back, and the focus returns.
  useEffect(() => {
    const desk = ref.current;
    if (!desk || !open) return;
    opener.current = document.activeElement;
    const root = document.documentElement;
    root.dataset.checkyDesk = "open";
    const parked: Element[] = [];
    for (const element of Array.from(document.body.children)) {
      if (element.contains(desk) || element.classList.contains("checky-layer") || element.hasAttribute("inert")) continue;
      element.setAttribute("inert", "");
      parked.push(element);
    }
    const phone = window.matchMedia("(max-width: 767px)").matches;
    const field = desk.querySelector<HTMLElement>('input[name="question"]:not([disabled])');
    (phone || !field ? desk : field).focus({ preventScroll: true });
    return () => {
      delete root.dataset.checkyDesk;
      for (const element of parked) element.removeAttribute("inert");
      // Back to where it was. Opened from his chat, whose field is gone now: to him. Opened by an address
      // (nothing had the focus): nowhere.
      const back = opener.current;
      if (back === null || back === document.body) {
        if (desk.contains(document.activeElement)) (document.activeElement as HTMLElement).blur();
        return;
      }
      const inside = desk.contains(back);
      const target = back instanceof HTMLElement && back.isConnected && !inside ? back : fallbackFocus();
      target?.focus({ preventScroll: true });
    };
    // fallbackFocus reads the stage, which lives as long as the companion.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  // Escape closes the desk; Tab stays inside it.
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      const desk = ref.current;
      if (!desk) return;
      if (event.key === "Escape" && !event.defaultPrevented) {
        event.preventDefault();
        closeRef.current();
        return;
      }
      if (event.key !== "Tab") return;
      const items = Array.from(desk.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((element) => element.getClientRects().length > 0);
      const first = items[0];
      const last = items.at(-1);
      if (!first || !last) return;
      const active = document.activeElement;
      if (event.shiftKey && (active === first || active === desk || !desk.contains(active))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (active === last || !desk.contains(active))) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 2400);
    return () => window.clearTimeout(timer);
  }, [copied]);

  const copyLink = async () => {
    if (!answerId) return;
    if (await copy(answerLink(answerId))) setCopied(true);
  };

  const heading = asking ?? (title || (busy ? "Drawing your answer…" : answerId ? "Checky's board" : "Nothing on the board yet"));
  const close = (
    <Button type="button" variant="ghost" size="icon" className="checky-desk__close" aria-label="Close Checky's desk" title="Close (Esc)" onClick={() => onClose()}>
      <XIcon aria-hidden="true" />
    </Button>
  );

  return (
    <div className="checky-desk-root" data-open={open ? "" : undefined}>
      <div className="checky-desk-scrim" aria-hidden="true" onClick={() => onClose()} />
      <section
        ref={ref}
        className="checky-desk"
        data-checky-board=""
        data-open={open ? "" : undefined}
        data-pane={pane}
        role="dialog"
        aria-modal="true"
        aria-label="Checky's desk"
        aria-busy={busy}
        tabIndex={-1}
        inert={!open}
      >
        {/* A phone: one pane at a time, his seat beside the switch while the answer shows. */}
        <div className="checky-desk__bar">
          <span className="checky-desk__barseat" data-checky-desk-seat="" aria-hidden="true" />
          <div className="checky-desk__switch" role="group" aria-label="Show">
            {(["chat", "answer"] as const).map((value) => (
              <button key={value} type="button" aria-pressed={pane === value} onClick={() => setPane(value)}>
                {value === "chat" ? "Chat" : "Answer"}
                {value === "answer" && busy ? <span className="checky-desk__pulse" aria-hidden="true" /> : null}
              </button>
            ))}
          </div>
          {close}
        </div>

        <div className="checky-desk__chat">
          <header className="checky-desk__band">
            <div className="checky-desk__who">
              <span className="checky-desk__seat" data-checky-desk-seat="" aria-hidden="true" />
              <div className="flex min-w-0 flex-col gap-0.5">
                <p className="checky-desk__name">Checky</p>
                <p className="checky-desk__line">{name ? `Ask me anything about ${name}.` : "Ask me anything."}</p>
              </div>
            </div>
            <div className="checky-desk__tabs">
              <div role="group" aria-label="Chat column" className="flex items-end gap-1">
                <button type="button" className="checky-desk__tab" aria-pressed={!history} onClick={() => onHistory(false)}>
                  Chat
                </button>
                <button type="button" className="checky-desk__tab" aria-pressed={history} onClick={() => onHistory(true)}>
                  History
                </button>
              </div>
              {onClear && !history ? (
                <button type="button" className="checky-desk__clear" onClick={onClear} disabled={thinking}>
                  Start over
                </button>
              ) : null}
            </div>
          </header>
          <div className="checky-desk__column">
            {history && repo ? <DeskHistory key={`${repo}-${open}`} repo={repo} active={answerId} onOpen={(id, text) => {
              onOpenAnswer(id, text);
              setPane("answer");
            }} /> : chat}
          </div>
        </div>

        <div className="checky-desk__board">
          <header className="checky-desk__head">
            <div className="flex min-w-0 flex-1 flex-col gap-1.5">
              <p className="checky-desk__eyebrow">{busy && (asking || title) ? "Drawing the answer to" : "Checky's board"}</p>
              <h2 id={titleId} className="checky-desk__title" title={title || undefined}>
                {heading}
              </h2>
            </div>
            <div className="checky-desk__actions">
              {answerId && !busy ? (
                <button type="button" className="checky-desk__copy" onClick={() => void copyLink()} aria-live="polite">
                  {copied ? <CheckIcon aria-hidden="true" /> : <LinkIcon aria-hidden="true" />}
                  {copied ? "Link copied" : "Copy link"}
                </button>
              ) : null}
              {close}
            </div>
          </header>
          <div className="checky-desk__body" aria-labelledby={titleId} role="region">
            {busy ? (
              <div className="checky-desk__sketch" role="status">
                <span className="sr-only">Checky is drawing the answer.</span>
                <div className="checky-desk__bone" data-shape="callout" />
                <div className="checky-desk__bone" data-shape="line" />
                <div className="checky-desk__bone" data-shape="short" />
                <div className="checky-desk__bone" data-shape="chart" />
                <div className="checky-desk__bone" data-shape="table" />
              </div>
            ) : answerId ? (
              <div key={answerId} className="checky-desk__view">
                {children}
              </div>
            ) : (
              <div className="checky-desk__empty">
                <MessagesSquareIcon aria-hidden="true" />
                <p className="font-medium text-foreground">Pick a question, or ask a new one.</p>
                <p>Its answer opens here, built from the notes on the board.</p>
              </div>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
