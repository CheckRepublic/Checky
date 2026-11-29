import { useCallback, useEffect, useRef } from "react";
import type { PointerEvent as ReactPointerEvent } from "react";

import { nearestSnap, type SnapPoint } from "@/lib/checkyGuide";

import { BOX_SELECTOR } from "./stage";
import type { CheckyApi } from "./types";

export interface CheckyDrag {
  /** Pointer down on Checky: the start of a click or of a drag. */
  onPointerDown: (event: ReactPointerEvent<HTMLElement>) => void;
  /** Whether the pointer gesture that just ended was a drag, so the click after it is ignored. */
  wasDrag: () => boolean;
}

/** Pixels between pointer down and a move that turn a click into a drag. */
const DRAG_AFTER = 6;
/** How near a drop must be to his seat to land in it. */
const SNAP_WITHIN = 140;
/** The corner seat of the stage, while the bar with his seat is scrolled away. */
const CORNER = { x: 8, y: 8, size: 48 };

function clamp(value: number, max: number): number {
  return Math.max(0, Math.min(value, max));
}

function prevent(event: Event): void {
  event.preventDefault();
}

/**
 * The box under his centre: the topmost element there that is not Checky himself (his figure and his
 * bubble), and the nearest box around it. The spotlight takes no pointer events, so it is not found.
 */
function boxAt(x: number, y: number): HTMLElement | null {
  const under = document.elementsFromPoint(x, y).find((element) => !element.closest(".checky-figure"));
  const box = under?.closest<HTMLElement>(BOX_SELECTOR);
  // Only boxes of the page, as in findBoxes: the panels of an answer on his board lie over the spotlight.
  return box?.closest("main") ? box : null;
}

/** His seat as a point to snap to: its centre, or the corner seat while the bar is out of view. */
function seatPoint(api: CheckyApi): SnapPoint<() => void> {
  const seat = Array.from(document.querySelectorAll<HTMLElement>("[data-checky-home]")).find((element) => element.getClientRects().length > 0);
  const box = seat?.getBoundingClientRect();
  const item = () => api.park("home");
  if (box && box.bottom > 0 && box.top + box.height / 2 > 0) return { x: box.left + box.width / 2, y: box.top + box.height / 2, item };
  return { x: CORNER.x + CORNER.size / 2, y: CORNER.y + CORNER.size / 2, item };
}

/**
 * Dragging Checky: pick up after 6 px, follow the pointer, land on the drop. Dropped on a box he stands in
 * its corner and the onDrop listeners hear of it; else he snaps to his seat when near, or stays where he
 * is. The drag ends only his walk: the bubble, a tour and the spotlight go on.
 */
export function useCheckyDrag(api: CheckyApi): CheckyDrag {
  const dragged = useRef(false);
  // The gesture between pointer down and pointer up: `stop` only removes its listeners, `drop` also lands him.
  const running = useRef<{ stop: () => void; drop: () => void } | null>(null);
  // Ends the wait for the click that follows a drag.
  const forget = useRef<(() => void) | null>(null);

  useEffect(
    () => () => {
      running.current?.stop();
      forget.current?.();
    },
    [],
  );

  const onPointerDown = useCallback(
    (event: ReactPointerEvent<HTMLElement>) => {
      if (event.button !== 0 || event.pointerType === "touch") return;
      if (event.pointerType !== "mouse" && !window.matchMedia("(pointer: fine)").matches) return;
      // A press holds the click of the user (a lead); a plain walk may be interrupted.
      if (api.still() || api.pressing()) return;
      const checky = api.element() ?? event.currentTarget;
      const start = checky.getBoundingClientRect();
      if (start.width === 0 || start.height === 0) return;
      // A gesture whose pointer up never came.
      running.current?.drop();

      const pointerId = event.pointerId;
      const startX = event.clientX;
      const startY = event.clientY;
      // The grabbed point as a share of his box, so it stays under the pointer when his size changes in the hand.
      const grabX = (startX - start.left) / start.width;
      const grabY = (startY - start.top) / start.height;
      let x = startX;
      let y = startY;
      let dragging = false;
      let frame = 0;
      const listeners = new AbortController();
      const { signal } = listeners;

      // His top left corner for the pointer at (x, y), kept inside the window. The size without the wiggle.
      const corner = () => {
        const width = checky.offsetWidth;
        const height = checky.offsetHeight;
        const root = document.documentElement;
        return {
          x: clamp(x - grabX * width, root.clientWidth - width),
          y: clamp(y - grabY * height, root.clientHeight - height),
          width,
          height,
        };
      };

      const stop = () => {
        listeners.abort();
        cancelAnimationFrame(frame);
        frame = 0;
        if (running.current === gesture) running.current = null;
      };

      // wasDrag() must still be true for the click that follows the pointer up, so it ends one task
      // after that click, or shortly after the drop when no click follows (a cancelled pointer).
      const waitForClick = () => {
        let after = 0;
        const passed = () => {
          after = window.setTimeout(done, 0);
        };
        const late = window.setTimeout(() => done(), 100);
        const done = () => {
          window.removeEventListener("click", passed, true);
          window.clearTimeout(late);
          window.clearTimeout(after);
          dragged.current = false;
          forget.current = null;
        };
        window.addEventListener("click", passed, true);
        forget.current = done;
      };

      const drop = () => {
        stop();
        if (!dragging) return;
        try {
          if (checky.hasPointerCapture(pointerId)) checky.releasePointerCapture(pointerId);
        } catch {
          // the pointer is gone already
        }
        const at = corner();
        api.effect(null);
        api.hold(null);
        const found = boxAt(at.x + at.width / 2, at.y + at.height / 2);
        // The box that holds his place on this page (the hero of the briefing) puts him home: the user
        // puts him back, and wants no explanation of it (docs/adr/0303).
        const home = found?.querySelector("[data-checky-perch]") ? found : null;
        const box = home ? null : found;
        if (home) api.park("home");
        else if (box) api.park(box, { corner: true });
        else {
          const snap = nearestSnap(at.x + at.width / 2, at.y + at.height / 2, [seatPoint(api)], SNAP_WITHIN);
          if (snap) snap.item();
          else api.park({ x: at.x, y: at.y });
        }
        api.effect("squash");
        // On a box the listener explains it, so his "put down" line would only be overwritten. In an
        // open bubble (a chat, a tour stop) the line would replace what the user reads there.
        const quiet = api.bubbleOpen();
        if (!box && !quiet) api.sayMoment("putDown");
        const heard = api.dropped(box);
        if (box && !heard && !quiet) api.sayMoment("putDown");
        waitForClick();
      };

      const gesture = { stop, drop };

      const onMove = (move: PointerEvent) => {
        if (move.pointerId !== pointerId) return;
        x = move.clientX;
        y = move.clientY;
        if (!dragging) {
          if (Math.hypot(x - startX, y - startY) <= DRAG_AFTER) return;
          dragging = true;
          forget.current?.();
          dragged.current = true;
          try {
            // Keeps the moves coming over a frame of another page and outside the window.
            checky.setPointerCapture(pointerId);
          } catch {
            // the window listeners still follow the pointer
          }
          api.effect("wiggle");
          if (!api.bubbleOpen()) api.sayMoment("pickedUp");
        }
        if (frame) return;
        frame = requestAnimationFrame(() => {
          frame = 0;
          const at = corner();
          api.hold({ x: at.x, y: at.y });
        });
      };

      const onUp = (up: PointerEvent) => {
        if (up.pointerId !== pointerId) return;
        x = up.clientX;
        y = up.clientY;
        drop();
      };

      // A cancelled pointer and a lost capture carry no position: he lands where he was last held.
      const onLost = (lost: PointerEvent) => {
        if (lost.pointerId === pointerId) drop();
      };

      window.addEventListener("pointermove", onMove, { signal });
      window.addEventListener("pointerup", onUp, { signal });
      window.addEventListener("pointercancel", onLost, { signal });
      checky.addEventListener("lostpointercapture", onLost, { signal });
      // After a context menu (ctrl click on a Mac) the pointer up never arrives.
      window.addEventListener("contextmenu", drop, { signal });
      // No text selection and no image drag by the browser while he is held.
      window.addEventListener("selectstart", prevent, { signal });
      window.addEventListener("dragstart", prevent, { signal });
      running.current = gesture;
    },
    [api],
  );

  const wasDrag = useCallback(() => dragged.current, []);

  return { onPointerDown, wasDrag };
}
