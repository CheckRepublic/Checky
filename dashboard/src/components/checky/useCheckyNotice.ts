import { useEffect, useEffectEvent } from "react";

import { boxTitle, findBoxes } from "@/lib/checkyBoxes";
import { pickNotable, seeBox } from "@/lib/checkyNotice";

import { SAY_MS } from "./stage";
import type { CheckyApi, CheckyPage } from "./types";

/** He looks around this long after he arrived before he walks to what he noticed. */
const LOOK_MS = 1200;
/** He stands at the box with his line this long; then the spotlight goes and he walks home. */
const STAY_MS = 6000;
/** How often he checks, while he stands there, whether someone else took him over. */
const WATCH_MS = 250;
/** Pixels a pointer moves before a press on him is a drag (useCheckyDrag). */
const DRAG_AFTER = 6;
/** Room above a box he scrolls to: the top bar and his line. */
const ROOM_ABOVE = 160;
const KEY = "checky:noticed:";

/** The pages noticed in this tab, for a browser that keeps no session storage. */
const noticedHere = new Set<string>();

function wasNoticed(path: string): boolean {
  if (noticedHere.has(path)) return true;
  try {
    return window.sessionStorage.getItem(KEY + path) !== null;
  } catch {
    return false;
  }
}

function remember(path: string): void {
  noticedHere.add(path);
  try {
    window.sessionStorage.setItem(KEY + path, "1");
  } catch {
    // no storage: the set above keeps it until the tab reloads
  }
}

const boardOpen = () => document.querySelector("[data-checky-board][data-open]") !== null;

/**
 * Checky reacts to a page by himself (docs/adr/0302): once per page of a tab session, after he arrived, he
 * walks to the most notable box, puts it in the spotlight and says one sentence read from it. A click on
 * him then asks about that box, as a drop on it does. Never on the greeting, and never while a tour, a
 * walk, a drag, his bubble, his board or a question has him.
 */
export function useCheckyNotice(api: CheckyApi, page: CheckyPage, touring: boolean): void {
  const taken = useEffectEvent(() => touring || api.busy() || api.asking() || api.bubbleOpen() || boardOpen());
  const { visit, first, led, pathname, repo } = page;

  useEffect(() => {
    if (first || repo === null || wasNoticed(pathname)) return;
    let state: "wait" | "walk" | "stay" | "done" = "wait";
    let timer = 0;
    let watch = 0;
    let box: HTMLElement | null = null;
    let line = "";
    let down: { x: number; y: number } | null = null;

    const finish = () => {
      state = "done";
      window.clearTimeout(timer);
      window.clearInterval(watch);
    };

    const stay = (target: HTMLElement) => {
      remember(pathname);
      state = "stay";
      api.spotlight(target);
      // No mark: the line quotes the page, and a page can hold model text (a verdict of the decision model).
      api.say(line, { ms: STAY_MS });
      const until = performance.now() + STAY_MS;
      watch = window.setInterval(() => {
        if (state !== "stay") return;
        // A drag, a tour, a question or his bubble has him now: the ring of this box goes.
        if (taken() || !target.isConnected) {
          api.spotlight(null);
          finish();
          return;
        }
        // The pointer on him: he does not walk away from under it.
        if (performance.now() < until || api.element()?.matches(":hover")) return;
        api.spotlight(null);
        finish();
        void api.walkTo("home");
      }, WATCH_MS);
    };

    const look = () => {
      if (state !== "wait") return;
      if (document.hidden || taken()) {
        finish();
        return;
      }
      const boxes = findBoxes();
      const notable = pickNotable(boxes.map((element) => seeBox(element, boxTitle(element))));
      const target = notable ? boxes[notable.index] : undefined;
      // Nothing calls for attention: he stays quiet, no filler line.
      if (!notable || !target) {
        finish();
        return;
      }
      box = target;
      line = notable.line;
      state = "walk";
      const top = target.getBoundingClientRect().top;
      if (top < ROOM_ABOVE || top > window.innerHeight * 0.6) {
        window.scrollTo({ top: Math.max(0, window.scrollY + top - ROOM_ABOVE), behavior: api.still() ? "auto" : "smooth" });
      }
      void api.walkTo(target, { corner: true }).then(() => {
        if (state !== "walk") return;
        // Someone took him on the way: what he noticed waits for the next visit.
        if (taken() || !target.isConnected) {
          finish();
          return;
        }
        stay(target);
      });
    };

    // Input while he looks around: the user reads or acts, so he does not pull the page away.
    const onInput = () => {
      if (state === "wait") finish();
    };
    const onDown = (event: PointerEvent) => {
      const me = api.element();
      down = me && event.target instanceof Node && me.contains(event.target) ? { x: event.clientX, y: event.clientY } : null;
      onInput();
    };
    // A click on him while he stands at the box asks about it: the drop flow of the companion explains it
    // and offers "Questions about this?" with the box as the About chip. In the capture phase of the
    // window, before his own click opens the usual bubble.
    const onClick = (event: MouseEvent) => {
      if (state !== "stay" || !box || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const me = api.element();
      if (!me || !(event.target instanceof Node) || !me.contains(event.target)) return;
      // The click that ends a drag is no click (a key gives detail 0 and no position).
      if (event.detail > 0 && down && Math.hypot(event.clientX - down.x, event.clientY - down.y) > DRAG_AFTER) return;
      event.preventDefault();
      event.stopPropagation();
      finish();
      // data-checky-say wins in describeBox, so the chat repeats what he noticed, not the general line of the box.
      const said = box.dataset.checkySay;
      box.dataset.checkySay = line;
      api.dropped(box);
      if (said === undefined) delete box.dataset.checkySay;
      else box.dataset.checkySay = said;
    };

    const passive = { passive: true, capture: true } as const;
    window.addEventListener("pointerdown", onDown, passive);
    window.addEventListener("keydown", onInput, passive);
    window.addEventListener("wheel", onInput, passive);
    window.addEventListener("touchmove", onInput, passive);
    window.addEventListener("click", onClick, true);

    // One microtask later, so his walk of this route change has started; then he looks once he stands.
    void Promise.resolve()
      .then(() => api.settled())
      .then(() => {
        // He led here and says where he is (stage.routeChanged): that line is read to its end first.
        if (state === "wait") timer = window.setTimeout(look, led ? SAY_MS : LOOK_MS);
      });

    return () => {
      finish();
      window.removeEventListener("pointerdown", onDown, passive);
      window.removeEventListener("keydown", onInput, passive);
      window.removeEventListener("wheel", onInput, passive);
      window.removeEventListener("touchmove", onInput, passive);
      window.removeEventListener("click", onClick, true);
    };
  }, [api, visit, first, led, pathname, repo]);
}
