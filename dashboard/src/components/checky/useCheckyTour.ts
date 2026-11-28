import { useEffect, useState } from "react";

import { MARK_BOARD, pickLine, type LineFacts } from "@/lib/checkyLines";
import type { CheckyTourStop } from "@/lib/checkyTypes";

import type { CheckyApi, CheckyPage } from "./types";

export interface CheckyTour {
  /** Starts the tour "Show me around". */
  start: () => void;
  /** Whether the tour runs. */
  active: boolean;
}

/** How often the tour looks whether its bubble is still open, in milliseconds. */
const WATCH_MS = 300;

/** The navigation item of a view, or null when the page does not show it (a hidden navigation). */
function navItem(id: string): HTMLElement | null {
  const item = document.querySelector<HTMLElement>(`[data-checky-nav="${id}"]`);
  return item && item.getClientRects().length > 0 ? item : null;
}

/**
 * The tour as one object outside of React, so it survives the page changes it makes. Only `active`
 * is React state, because the companion renders with it.
 */
function createTour(api: CheckyApi, setActive: (active: boolean) => void) {
  let stops: CheckyTourStop[] = [];
  let running = false;
  /** The stop he shows or walks to. */
  let index = 0;
  /** He pressed the item of the stop and its page has not arrived yet. */
  let waiting = false;
  /** The visit the tour has seen last. A page with another number is a route change. */
  let visit = 0;
  /** Counts every step of the tour, so a chip or an arrival of an older step does nothing. */
  let step = 0;
  let watch = 0;
  const said: { tourStart: string | null; tourNext: string | null; tourEnd: string | null } = { tourStart: null, tourNext: null, tourEnd: null };

  const line = (moment: "tourStart" | "tourNext" | "tourEnd", facts?: LineFacts): string => {
    const text = pickLine(moment, said[moment], facts);
    said[moment] = text;
    return text;
  };

  const end = () => {
    step += 1;
    window.clearInterval(watch);
    running = false;
    waiting = false;
    setActive(false);
  };

  const finish = () => {
    end();
    // "Ask me anything": the focus goes to the field, so the user can type at once.
    api.openBubble({ text: line("tourEnd"), chips: [], field: true }, { focus: true });
  };

  const show = (at: number) => {
    const stop = stops[at];
    if (!stop) return;
    step += 1;
    const mine = step;
    index = at;
    waiting = false;
    api.openBubble(
      {
        text: stop.line,
        mark: MARK_BOARD,
        field: false,
        chips: [
          {
            id: "tour-next",
            label: at === stops.length - 1 ? "Done" : "Next",
            run: () => {
              if (step === mine) go(at + 1, () => api.say(line("tourNext", { left: stops.length - at - 1 })));
            },
          },
          {
            id: "tour-stop",
            label: "Stop",
            run: () => {
              if (step !== mine) return;
              end();
              api.closeBubble();
              // As after Escape: the focus goes back to him, not to the top of the page.
              api.element()?.focus({ preventScroll: true });
            },
          },
        ],
      },
      // The focus goes to "Next", so the tour can be walked with the Enter key.
      { focus: true },
    );
    // The bubble tells nobody when Escape or a click outside closes it, so the tour looks for itself.
    // It may open a moment late: only a bubble that was open and is closed ends the tour.
    let seen = false;
    window.clearInterval(watch);
    watch = window.setInterval(() => {
      if (api.bubbleOpen()) seen = true;
      else if (seen) end();
    }, WATCH_MS);
  };

  /** Goes to the stop `from`, or to the first one after it whose item is in the page. */
  function go(from: number, say: () => void) {
    step += 1;
    window.clearInterval(watch);
    visit = api.page().visit;
    for (let at = from; at < stops.length; at += 1) {
      const stop = stops[at];
      if (!stop) continue;
      // He is on this page already: a press of its item would lead nowhere.
      if (api.page().view === stop.nav) {
        say();
        show(at);
        return;
      }
      const item = navItem(stop.nav);
      if (!item) continue;
      index = at;
      waiting = true;
      api.closeBubble();
      say();
      void api.press(item);
      return;
    }
    finish();
  }

  const start = () => {
    end();
    const found = (api.info()?.tour ?? []).filter((stop) => navItem(stop.nav) !== null);
    if (found.length === 0) {
      api.sayMoment("unknown");
      return;
    }
    stops = found;
    running = true;
    setActive(true);
    go(0, () => api.say(line("tourStart", { stops: found.length })));
  };

  /** A page arrived. The stop he pressed: he shows it. Any other page: the user went his own way. */
  const pageChanged = (page: CheckyPage) => {
    if (!running || page.visit === visit) return;
    visit = page.visit;
    if (!waiting || page.view !== stops[index]?.nav) {
      end();
      return;
    }
    waiting = false;
    step += 1;
    const mine = step;
    const at = index;
    void api.settled().then(() => {
      if (step === mine) show(at);
    });
  };

  return { start, end, pageChanged };
}

/** The tour "Show me around": he presses the item of each stop and says its line on arrival. */
export function useCheckyTour(api: CheckyApi, page: CheckyPage): CheckyTour {
  const [active, setActive] = useState(false);
  // `api` is one stable object (see types.ts), so the tour is built once.
  const [tour] = useState(() => createTour(api, setActive));

  useEffect(() => {
    tour.pageChanged(page);
  }, [tour, page]);

  // Stops the watch timer when the companion goes away.
  useEffect(() => tour.end, [tour]);

  return { start: tour.start, active };
}
