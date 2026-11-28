import { useEffect, useState } from "react";

import { describeBox, findBoxes, mainBox } from "@/lib/checkyBoxes";
import { THINKING_LINE } from "@/lib/checkyExplainClient";
import { PAGE_LINES, tourStops, type TourNav } from "@/lib/checkyGuide";
import { MARK_BOARD, MARK_WRITTEN, pickLine, type LineFacts } from "@/lib/checkyLines";

import { askLine } from "./explainBox";
import type { BubbleChip, CheckyApi, CheckyPage } from "./types";

export interface CheckyTour {
  /** Starts the tour "Show me around": every tab of the bar, one box each. */
  start: () => void;
  /** Starts the guided walk through the boxes of this page ("Show me" in the briefing hero), without the box of `from`. */
  walk: (from?: HTMLElement) => void;
  /** Whether a tour or a walk shows its stop now. false while it pauses (its bubble closed). */
  active: boolean;
}

/** How often the tour looks whether its bubble is still open, in milliseconds. */
const WATCH_MS = 300;
/** How long he looks for the box of a page that has just arrived; parts of a page mount late (the map). */
const FIND_MS = 1000;
/** Pixels a pointer moves before a press on him is a drag (useCheckyDrag). */
const DRAG_AFTER = 6;
/** Room above a box that is scrolled to, for his bubble. */
const ROOM_ABOVE = 96;
/** How many of the next walk stops get their line while he shows one, so Next is instant. */
const AHEAD = 2;

/** One stop: a tab he presses and the box of its page, or a box of this page (a walk). */
interface Stop {
  nav: TourNav | null;
  /** The count of the route for this stop, said before the model line. null: none (a walk, no count). */
  line: string | null;
  box: HTMLElement | null;
}

/** The navigation item of a view, or null when the page does not show it (a hidden navigation). */
function navItem(id: string): HTMLElement | null {
  const item = document.querySelector<HTMLElement>(`[data-checky-nav="${id}"]`);
  return item && item.getClientRects().length > 0 ? item : null;
}

const nextFrame = () => new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));

/**
 * The tour as one object outside of React, so it survives the page changes it makes and a drag. Only
 * `active` is React state, because the companion renders with it. One machine for both: the tour
 * "Show me around" (a stop per tab) and the walk "Show me" (a stop per box of the page).
 */
function createTour(api: CheckyApi, setActive: (active: boolean) => void) {
  let kind: "tour" | "walk" | null = null;
  let stops: Stop[] = [];
  let running = false;
  /** Its bubble was closed: the stop waits for a click on him. */
  let paused = false;
  /** The stop he shows or walks to. */
  let index = 0;
  /** He pressed the item of the stop and its page has not arrived yet. */
  let waiting = false;
  /** The visit the tour has seen last. A page with another number is a route change. */
  let visit = 0;
  /** Counts every step of the tour, so a chip or an arrival of an older step does nothing. */
  let step = 0;
  let watch = 0;
  /** He shows the thinking drawing while the line of a stop is on its way. */
  let pondering = false;
  const said: { tourStart: string | null; tourNext: string | null; tourEnd: string | null } = { tourStart: null, tourNext: null, tourEnd: null };

  const line = (moment: "tourStart" | "tourNext" | "tourEnd", facts?: LineFacts): string => {
    const text = pickLine(moment, said[moment], facts);
    said[moment] = text;
    return text;
  };

  const think = () => {
    pondering = true;
    api.setMood("thinking");
  };

  /** Back to the mood of his place. A drawing set before a walk would come back after it. */
  const calm = () => {
    if (!pondering) return;
    pondering = false;
    api.setMood(null);
  };

  const end = () => {
    step += 1;
    calm();
    window.clearInterval(watch);
    running = false;
    paused = false;
    waiting = false;
    kind = null;
    setActive(false);
  };

  /** Ends early ("Stop"): the bubble closes, the light goes out, and he goes back to his seat. */
  const quit = () => {
    end();
    api.spotlight(null);
    api.closeBubble();
    // As after Escape: the focus goes back to him, not to the top of the page.
    api.element()?.focus({ preventScroll: true });
    void api.walkTo("home");
  };

  /** The last stop is done: he goes back to his seat and says the last line there, with the question field. */
  const finish = () => {
    end();
    const mine = step;
    api.spotlight(null);
    api.closeBubble();
    void api.walkTo("home").then(() => {
      // "Ask me anything": the focus goes to the field, so the user can type at once.
      if (step === mine) api.openBubble({ text: line("tourEnd"), chips: [], field: true }, { focus: true });
    });
  };

  /** Its bubble was closed (Escape, a click outside, a click on him): the stop waits, in the dark. */
  const pause = () => {
    step += 1;
    calm();
    window.clearInterval(watch);
    paused = true;
    waiting = false;
    setActive(false);
    api.spotlight(null);
  };

  /** Scrolls a box into the window when it is not in it, with room above it for his bubble. */
  const bring = (box: HTMLElement) => {
    const rect = box.getBoundingClientRect();
    const height = window.innerHeight;
    if (rect.top >= 0 && rect.bottom <= height) return;
    const delta = rect.height > height - ROOM_ABOVE ? rect.top - ROOM_ABOVE : rect.top - (height - rect.height) / 2;
    window.scrollTo({ top: window.scrollY + delta, behavior: api.still() ? "auto" : "smooth" });
  };

  /** The box of a tour stop on the page that just arrived: its named target, waited for a moment. */
  async function pageBox(mine: number): Promise<HTMLElement | null> {
    const until = performance.now() + FIND_MS;
    for (;;) {
      const box = mainBox();
      if (box?.hasAttribute("data-checky-target") || performance.now() > until) return box;
      await new Promise((resolve) => window.setTimeout(resolve, 80));
      if (step !== mine) return null;
    }
  }

  /** The box of a walk stop. A box the page drew anew is found again by its title. */
  function walkBox(stop: Stop): HTMLElement | null {
    if (stop.box?.isConnected) return stop.box;
    const title = stop.box ? describeBox(stop.box).title : "";
    return findBoxes().find((box) => title !== "" && describeBox(box).title === title) ?? null;
  }

  /** He is on the page of stop `at`: he walks to its box, lights it, and opens its scene. */
  async function show(at: number) {
    step += 1;
    const mine = step;
    const stop = stops[at];
    if (!stop) return;
    index = at;
    waiting = false;
    window.clearInterval(watch);
    // Next may still scroll the new page to its top: one frame later the boxes are where they stay.
    if (stop.nav) await nextFrame();
    const box = stop.nav ? await pageBox(mine) : walkBox(stop);
    if (step !== mine) return;
    // The line is asked now, so it is on its way while he walks; the next walk stops too.
    if (box) askLine(box);
    if (!stop.nav) {
      for (const next of stops.slice(at + 1, at + 1 + AHEAD)) {
        const element = walkBox(next);
        if (element) askLine(element);
      }
    }
    if (box) {
      bring(box);
      api.spotlight(box);
      await api.walkTo(box, { corner: true });
      if (step !== mine) return;
      // A route change clears the light; lit again after the walk, it stays on this page's box.
      api.spotlight(box);
    }
    const last = at === stops.length - 1;
    const chips: BubbleChip[] = [
      {
        id: "tour-next",
        label: last ? "Done" : "Next",
        run: () => {
          if (step !== mine) return;
          if (last) finish();
          else go(at + 1, 1, () => api.say(line("tourNext", { left: stops.length - at - 1 })));
        },
      },
    ];
    if (at > 0) {
      chips.push({
        id: "tour-back",
        label: "Back",
        run: () => {
          if (step === mine) go(at - 1, -1);
        },
      });
    }
    // Without a way out, a paused tour would take every later click on him.
    if (!last) {
      chips.push({
        id: "tour-stop",
        label: "Stop",
        run: () => {
          if (step === mine) quit();
        },
      });
    }
    // Without a model line: the count of the route, else the line of the box. Only the counts of the route
    // are from the board alone; the line of a box may quote its model text (a headline, a tile title).
    const fallback = stop.line ?? (box ? describeBox(box).line : stop.nav ? PAGE_LINES[stop.nav] : "");
    const fallbackMark = stop.line ? MARK_BOARD : undefined;
    // The model says what the box means (docs/adr/0305); the count of the route stays in front, as it adds facts.
    const explained = (model: string) => (stop.line ? `${stop.line} ${model}` : model);
    const ask = box ? askLine(box) : null;
    let text = fallback;
    let mark = fallbackMark;
    if (ask?.ready) {
      text = explained(ask.ready);
      mark = MARK_WRITTEN;
    } else if (ask) {
      text = stop.line ? `${stop.line} ${THINKING_LINE}` : THINKING_LINE;
      think();
    }
    // The focus goes to "Next", so the tour can be walked with the Enter key.
    api.openBubble({ text, mark, field: false, chips }, { focus: true });
    if (ask && !ask.ready) {
      void ask.line.then((model) => {
        if (step !== mine) return;
        calm();
        // No line within WAIT_MS, or it failed: the line of the box, so he never goes silent.
        api.sceneLine(model ? explained(model) : fallback, model ? MARK_WRITTEN : fallbackMark);
      });
    }
    // The bubble tells nobody when Escape or a click outside closes it, so the tour looks for itself.
    // It may open a moment late: only a bubble that was open and is closed pauses the tour.
    let seen = false;
    watch = window.setInterval(() => {
      if (api.bubbleOpen()) seen = true;
      else if (seen && step === mine) pause();
    }, WATCH_MS);
  }

  /** Goes to stop `from`, or on in `direction` to the first one whose item is in the page. */
  function go(from: number, direction: 1 | -1, say?: () => void) {
    step += 1;
    calm();
    window.clearInterval(watch);
    paused = false;
    setActive(true);
    for (let at = from; at >= 0 && at < stops.length; at += direction) {
      const next = stops[at];
      if (!next) continue;
      // A box of this page, or the page of the stop is open already: a press would lead nowhere.
      if (!next.nav || api.page().view === next.nav) {
        api.closeBubble();
        say?.();
        void show(at);
        return;
      }
      const item = navItem(next.nav);
      if (!item) continue;
      index = at;
      waiting = true;
      visit = api.page().visit;
      api.closeBubble();
      say?.();
      void api.press(item);
      return;
    }
    if (direction === 1) finish();
    else void show(index);
  }

  /** A click on him while the tour pauses: the stop it paused at comes back. Says whether it did. */
  const resume = (): boolean => {
    if (!running || !paused) return false;
    go(index, 1);
    return true;
  };

  /**
   * A second start while it runs: the stop it shows stays (bug: he jittered and said it all again). Only
   * a bubble that is closed (paused, or closed by the click that started it again) comes back.
   */
  const again = () => {
    if (paused || (!waiting && !api.bubbleOpen())) go(index, 1);
  };

  /** "Show me around": one stop per tab of the bar, in its order. */
  const start = () => {
    if (running && kind === "tour") {
      again();
      return;
    }
    end();
    const ids = Array.from(document.querySelectorAll<HTMLElement>("[data-checky-nav]"))
      .filter((item) => item.getClientRects().length > 0)
      .map((item) => item.dataset.checkyNav ?? "");
    const found = tourStops(ids, api.info()?.tour ?? []);
    if (found.length === 0) {
      api.sayMoment("unknown");
      return;
    }
    stops = found.map((entry) => ({ ...entry, box: null }));
    kind = "tour";
    running = true;
    visit = api.page().visit;
    go(0, 1, () => api.say(line("tourStart", { stops: found.length })));
  };

  /** "Show me": one stop per box of this page, except the box of the control that started it. */
  const walk = (from?: HTMLElement) => {
    if (running && kind === "walk") {
      again();
      return;
    }
    const boxes = findBoxes().filter((box) => !from || !box.contains(from));
    if (boxes.length === 0) return;
    end();
    stops = boxes.map((box) => ({ nav: null, line: null, box }));
    // The first stops get their lines while he says the lead line and walks there.
    for (const stop of stops.slice(0, AHEAD)) if (stop.box) askLine(stop.box);
    kind = "walk";
    running = true;
    visit = api.page().visit;
    go(0, 1, () => api.sayMoment("lead"));
  };

  /** A page arrived. The stop he pressed: he shows it. Any other page: the user went his own way. */
  const pageChanged = (page: CheckyPage) => {
    if (!running || page.visit === visit) return;
    visit = page.visit;
    const at = stops[index];
    if (paused || !waiting || !at || page.view !== at.nav) {
      end();
      return;
    }
    // At once, not after his walk to the seat: he goes from the tab straight to the box.
    void show(index);
  };

  return { start, walk, end, resume, pageChanged, paused: () => running && paused };
}

/**
 * The tour "Show me around" and the walk "Show me": he presses the tab of each stop (or stays on the
 * page), walks to its box, puts it in the spotlight and says its line, with Next, Back and Stop.
 */
export function useCheckyTour(api: CheckyApi, page: CheckyPage): CheckyTour {
  const [active, setActive] = useState(false);
  // `api` is one stable object (see types.ts), so the tour is built once.
  const [tour] = useState(() => createTour(api, setActive));

  useEffect(() => {
    tour.pageChanged(page);
  }, [tour, page]);

  // Clicks the tour takes over, in the capture phase of the window, before the page and the companion:
  // a control with data-checky-show starts the walk, and a click on him while the tour pauses resumes it.
  useEffect(() => {
    let down: { x: number; y: number } | null = null;
    const onDown = (event: PointerEvent) => {
      const me = api.element();
      down = me && event.target instanceof Node && me.contains(event.target) ? { x: event.clientX, y: event.clientY } : null;
    };
    const onClick = (event: MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const target = event.target instanceof Element ? event.target : null;
      const me = api.element();
      if (!target || !me) return;
      const show = target.closest<HTMLElement>("[data-checky-show]");
      if (show) {
        // The link stays the way without him: here it would jump to the first box under his walk.
        event.preventDefault();
        event.stopPropagation();
        tour.walk(show);
        return;
      }
      // An open bubble is closed by the click as always: a drop on a box opens one of its own.
      if (!me.contains(target) || !tour.paused() || api.bubbleOpen()) return;
      // The click that ends a drag is no click (a key gives detail 0 and no position).
      if (event.detail > 0 && down && Math.hypot(event.clientX - down.x, event.clientY - down.y) > DRAG_AFTER) return;
      event.preventDefault();
      event.stopPropagation();
      tour.resume();
    };
    window.addEventListener("pointerdown", onDown, true);
    window.addEventListener("click", onClick, true);
    return () => {
      window.removeEventListener("pointerdown", onDown, true);
      window.removeEventListener("click", onClick, true);
    };
  }, [api, tour]);

  // Stops the watch timer when the companion goes away.
  useEffect(() => tour.end, [tour]);

  return { start: tour.start, walk: tour.walk, active };
}
