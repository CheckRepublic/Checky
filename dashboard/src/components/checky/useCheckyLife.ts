import { useCallback, useEffect, useRef } from "react";

import { MOOD_LEADS, pickOf } from "@/lib/checkyLines";
import { isBriefingMood } from "@/lib/mascot";
import type { MascotMood } from "@/lib/mascot";

import type { CheckyApi, CheckyPage } from "./types";

export interface CheckyLife {
  /** The pointer came over Checky. */
  onPointerEnter: () => void;
  /** A double click on Checky. */
  onDoubleClick: () => void;
}

/** Without pointer or key input for this long he falls asleep. */
const IDLE_MS = 90_000;
/** The pointer wakes him from this distance to his box. */
const WAKE_PX = 120;
/** He reacts to the pointer over him at most once in this time. */
const HOVER_GAP_MS = 20_000;
/** How long a line stays in the small bubble (the default of SayOptions.ms). */
const LINE_MS = 3_500;
/** One cycle of a drawing, plus a margin so the companion has ended its own `once` before. */
const CYCLE_MS = 2_400 + 100;

interface LifeState {
  asleep: boolean;
  /** performance.now() of the last pointer or key input. */
  lastInput: number;
  /** No reaction to the pointer over him before this time. */
  hoverFrom: number;
  /** The drawing he rests in on this page: null is the mood of his place, attentive after a fright. */
  rest: MascotMood | null;
  restTimer: number | undefined;
  lastLead: string | null;
}

/** Sleep and wake, hover, petting, the reaction on arrival. It draws nothing itself. */
export function useCheckyLife(api: CheckyApi, page: CheckyPage): CheckyLife {
  // Refs, not state: nothing here is drawn by this hook, so nothing here may cause a render.
  const state = useRef<LifeState>({ asleep: false, lastInput: 0, hoverFrom: 0, rest: null, restTimer: undefined, lastLead: null });

  /** He just spoke: the pointer over him must not replace that line with "Hm?". */
  const hush = useCallback(() => {
    const s = state.current;
    s.hoverFrom = Math.max(s.hoverFrom, performance.now() + LINE_MS);
  }, []);

  /** One cycle of a drawing. `once` ends in the mood of his place, so after a fright this puts him back to attentive. */
  const flash = useCallback(
    (mood: MascotMood) => {
      const s = state.current;
      api.setMood(mood, { once: true });
      window.clearTimeout(s.restTimer);
      if (!s.rest) return;
      s.restTimer = window.setTimeout(() => {
        if (s.rest && !s.asleep && !api.busy() && !api.asking()) api.setMood(s.rest);
      }, CYCLE_MS);
    },
    [api],
  );

  // Sleep after 90 s without input, wake on a key or when the pointer comes near.
  useEffect(() => {
    const s = state.current;
    s.lastInput = performance.now();

    const near = (event: PointerEvent) => {
      const box = api.element()?.getBoundingClientRect();
      if (!box) return false;
      const dx = Math.max(box.left - event.clientX, 0, event.clientX - box.right);
      const dy = Math.max(box.top - event.clientY, 0, event.clientY - box.bottom);
      return Math.hypot(dx, dy) <= WAKE_PX;
    };
    const wake = (aloud: boolean) => {
      // A walk, a drag or a question has the drawing now. He stays asleep for the next input.
      if (api.busy() || api.asking()) return;
      s.asleep = false;
      api.setMood(s.rest);
      // With the full bubble open the user reads or types there: no line on top of it.
      if (!aloud || api.bubbleOpen()) return;
      api.sayMoment("wake");
      hush();
    };

    const onMove = (event: PointerEvent) => {
      s.lastInput = performance.now();
      if (s.asleep && near(event)) wake(true);
    };
    // A press far from him wakes him without a word, so he is awake before a click makes him lead.
    const onDown = (event: PointerEvent) => {
      s.lastInput = performance.now();
      if (s.asleep) wake(near(event));
    };
    const onKey = () => {
      s.lastInput = performance.now();
      if (s.asleep) wake(true);
    };
    // Who scrolls with the wheel reads, and is not idle. It does not wake him.
    const onWheel = () => {
      s.lastInput = performance.now();
    };

    // One timer, armed again only when it fires: an input only notes its time.
    let timer = 0;
    const check = () => {
      const idle = performance.now() - s.lastInput;
      timer = window.setTimeout(check, idle < IDLE_MS ? IDLE_MS - idle : IDLE_MS);
      if (idle < IDLE_MS || s.asleep || api.busy() || api.asking() || api.bubbleOpen()) return;
      s.asleep = true;
      api.setMood("sleepy");
    };
    timer = window.setTimeout(check, IDLE_MS);

    const passive = { passive: true } as const;
    window.addEventListener("pointermove", onMove, passive);
    window.addEventListener("pointerdown", onDown, passive);
    window.addEventListener("keydown", onKey, passive);
    window.addEventListener("wheel", onWheel, passive);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerdown", onDown);
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("wheel", onWheel);
    };
  }, [api, hush]);

  // The reaction on arrival. The fields, not the page object: it must run once per route change.
  const { visit, first, led, view } = page;
  useEffect(() => {
    const s = state.current;
    // A page change is input, and the sleep and the resting drawing belonged to the last page.
    s.lastInput = performance.now();
    const stale = s.asleep || s.rest !== null;
    s.asleep = false;
    s.rest = null;

    let live = true;
    // One microtask later, so every effect of this route change has run and his walk has started.
    void Promise.resolve()
      .then(() => api.settled())
      .then(() => {
        // A question, a new walk or a drag has him now: never interrupt it.
        if (!live || api.busy() || api.asking()) return;
        if (stale) api.setMood(null);
        // The greeting, or the line of his own lead, has the word here.
        if (first || led) {
          hush();
          return;
        }

        const mood = api.placeMood();
        if (mood === "happy") {
          // The companion plays the drawing of his place for one cycle itself: a flash would play it twice.
          api.effect("hop");
        } else if (mood === "alarmed") {
          s.rest = "attentive";
          flash("alarmed");
        }
        // The only line he says unasked on a page: a few words before the fact line at his place.
        if (view !== "briefing" || !isBriefingMood(mood) || api.bubbleOpen()) return;
        s.lastLead = pickOf(MOOD_LEADS[mood], s.lastLead);
        api.say(s.lastLead);
        hush();
      });

    return () => {
      live = false;
      window.clearTimeout(s.restTimer);
    };
  }, [api, flash, hush, visit, first, led, view]);

  const onPointerEnter = useCallback(() => {
    const s = state.current;
    const now = performance.now();
    // Asleep: the pointer coming near has woken him, or the press of a finger does it next.
    if (s.asleep || now < s.hoverFrom) return;
    if (api.bubbleOpen() || api.busy() || api.asking()) return;
    // A finger does not hover: its tap opens the bubble.
    if (!window.matchMedia("(hover: hover)").matches) return;
    s.hoverFrom = now + HOVER_GAP_MS;
    flash("attentive");
    api.sayMoment("hover");
  }, [api, flash]);

  const onDoubleClick = useCallback(() => {
    if (api.busy() || api.asking()) return;
    flash("happy");
    api.sayMoment("petted");
    hush();
  }, [api, flash, hush]);

  return { onPointerEnter, onDoubleClick };
}
