"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";

import { askQuestion, type AskState } from "@/app/[repo]/ask/actions";
import { PAGE_LINES, matchView, viewOf } from "@/lib/checkyGuide";
import { MARK_BOARD, MARK_MODEL, greetingMoment, pickLine, type LineFacts, type LineMoment } from "@/lib/checkyLines";
import type { CheckyInfo } from "@/lib/checkyTypes";
import { DEFAULT_MASCOT_VARIANT, MASCOT_MOODS, mascotSrc, type MascotMood } from "@/lib/mascot";
import { PERSONA_PARAM, parsePersona, withPersona } from "@/lib/persona";

import { BUBBLE_ID, CheckyBubble } from "./CheckyBubble";
import "./companion.css";
import type { BubbleChip, BubbleScene, CheckyApi, CheckyPage, CheckySpot, SayOptions, SpotOptions } from "./types";
import { useCheckyDrag } from "./useCheckyDrag";
import { useCheckyLife } from "./useCheckyLife";
import { useCheckyTour } from "./useCheckyTour";

/** Below this window width he does not walk, and the dock is smaller. */
const PHONE_WIDTH = 640;
const DOCK_GAP = 20;
/** One cycle of a drawing. After it a looping drawing gives way to its still copy. */
const CYCLE_MS = 2400;
/**
 * The waving drawing is one loop of 6 s: he waves for 1.6 s, then points down at the search button of the
 * start page. As a greeting on any page only the wave plays; in his place on the start page the whole loop.
 */
const WAVE_MS = 1600;
const WAVE_AND_POINT_MS = 6000;
const SAY_MS = 3500;
/** His place must be out of the window this long before he comes to the dock. */
const AWAY_MS = 400;
/** How long the control he presses stays yellow, and how long he waits before its click. */
const PRESS_MS = 400;
/** After this time without the page of the answer, the redirect of the question was dropped. */
const ANSWER_WAIT_MS = 4000;
const GREETED_KEY = "checky:greeted";
const NO_ANSWER: AskState = { error: null, text: "", usage: null };

/** Top left corner and edge length of Checky, in window coordinates. */
interface Box {
  x: number;
  y: number;
  size: number;
}

/**
 * Where he stands or goes. "fill": he takes the box like a place. "corner": inside the top right corner.
 * "on": on top of a control he presses. "after": behind the last line of its text (a headline).
 */
type Anchor =
  | { kind: "home" }
  | { kind: "dock" }
  | { kind: "point"; x: number; y: number }
  | { kind: "element"; element: HTMLElement; how: "fill" | "corner" | "on" | "after" };

/** What he does when the page he led to has arrived. */
interface Arrival {
  mark: string;
  /** Scroll the answer into view while he walks to it. */
  scroll: boolean;
  /** The address the answer of a question redirects to, and what to do when the browser never got there. */
  href?: string;
  missed?: () => void;
}

interface StageParts {
  figure: HTMLElement;
  button: HTMLButtonElement;
  body: HTMLElement;
  face: HTMLElement;
  images: [HTMLImageElement, HTMLImageElement];
}

/** What the component hands the stage on every render. */
interface StageLink {
  page: CheckyPage;
  info: CheckyInfo | null;
  /** A question runs. */
  asking: boolean;
  /** The address names an answer, so a place inside #answer is his home. */
  answer: boolean;
  facts: LineFacts;
  showLine: (text: string, mark: string | undefined, count: number) => void;
  hideLine: () => void;
  openFull: (scene: BubbleScene | undefined, focus: boolean) => void;
  closeFull: () => void;
  /** He pressed a control that leads to another page. */
  markLed: () => void;
}

const START_PAGE: CheckyPage = { pathname: "/", repo: null, view: "start", visit: 0, first: false, led: false };

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(value, Math.max(min, max)));
}

function ease(t: number): number {
  return t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2;
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

/** Whether an element takes room in the page (not inside a closed tab or fold). */
function shown(element: Element): boolean {
  return element.isConnected && element.getClientRects().length > 0;
}

/** The text of an element as a range, to ask for its boxes. A heading is as wide as its column; its text is not. */
function textOf(element: Element): Range {
  const range = document.createRange();
  range.selectNodeContents(element);
  return range;
}

function overlap(a: { x: number; y: number; w: number; h: number }, b: DOMRect | null): number {
  if (!b) return 0;
  const w = Math.min(a.x + a.w, b.right) - Math.max(a.x, b.left);
  const h = Math.min(a.y + a.h, b.bottom) - Math.max(a.y, b.top);
  return w > 0 && h > 0 ? w * h : 0;
}

/**
 * How much of a box is over content of the page, from 0 to 1: nine points of it are looked up, and a
 * point counts when a control, a drawing or a line of text is under it. A heading is as wide as its
 * column, so the lines of its text are asked, not its box. Checky's own layer does not count.
 */
function covered(box: { x: number; y: number; w: number; h: number }): number {
  const range = document.createRange();
  let hits = 0;
  for (const fx of [1 / 6, 3 / 6, 5 / 6]) {
    for (const fy of [1 / 6, 3 / 6, 5 / 6]) {
      const x = box.x + box.w * fx;
      const y = box.y + box.h * fy;
      const under = document.elementsFromPoint(x, y).find((element) => !element.closest(".checky-layer"));
      if (!under) continue;
      if (under.closest("a, button, input, textarea, select, label, img, svg, canvas")) {
        hits += 1;
        continue;
      }
      range.selectNodeContents(under);
      if (Array.from(range.getClientRects()).some((line) => x >= line.left && x <= line.right && y >= line.top && y <= line.bottom)) hits += 1;
    }
  }
  return hits / 9;
}

/** Whether the address of the window is `href` (path and answer; the persona does not count). */
function isHere(href: string): boolean {
  const url = new URL(href, window.location.origin);
  return url.pathname === window.location.pathname && url.searchParams.get("answer") === new URLSearchParams(window.location.search).get("answer");
}

/** Whether a click on this control opens another page of the dashboard. */
function leadsAway(control: HTMLElement): boolean {
  const link = control.closest("a");
  return link !== null && link.href !== "" && link.origin === window.location.origin && !isHere(link.href);
}

/**
 * Where the redirect of a server action goes. Next rejects the call of an action that redirects with
 * an error whose digest is "NEXT_REDIRECT;<type>;<address>;<status>;" (next/dist/client/components/redirect-error).
 */
function redirectTarget(error: unknown): string | null {
  const digest = typeof error === "object" && error !== null && "digest" in error ? error.digest : null;
  if (typeof digest !== "string" || !digest.startsWith("NEXT_REDIRECT;")) return null;
  return digest.split(";").slice(2, -2).join(";") || null;
}

function firstOfSession(): boolean {
  try {
    return window.sessionStorage.getItem(GREETED_KEY) === null;
  } catch {
    return false;
  }
}

/**
 * Checky's body: where he stands, how he walks, which drawing he shows. One object outside of React,
 * because none of this may cause a render: a walk writes styles on every frame, and nothing runs
 * while he stands still. The component hands it the page on every render (`sync`) and gets the lines
 * and the full bubble back through `StageLink`.
 */
function createStage() {
  let parts: StageParts | null = null;
  let link: StageLink = {
    page: START_PAGE,
    info: null,
    asking: false,
    answer: false,
    facts: {},
    showLine: () => {},
    hideLine: () => {},
    openFull: () => {},
    closeFull: () => {},
    markLed: () => {},
  };
  let bubble: HTMLElement | null = null;
  /** Where the bubble was placed, from his top left corner. */
  let bubbleAt: { dx: number; dy: number } | null = null;
  let observer: ResizeObserver | null = null;

  let anchor: Anchor = { kind: "home" };
  /** The first visible place of this page, or null: then the dock is his home. */
  let home: HTMLElement | null = null;
  /** His place is scrolled out of the window, so he is in the dock for now. */
  let away = false;
  let outSince = 0;
  let viewTimer = 0;
  let size = 64;
  /** His first drawing has loaded: he is visible and the drawings in the places are hidden. */
  let ready = false;

  let walking = false;
  let pressing = false;
  let held = false;
  let frame = 0;
  let endWalk: (() => void) | null = null;
  let pressCount = 0;
  let returnTimer = 0;
  /** The control whose click he sends himself, so the lead does not catch it again. */
  let passing: HTMLElement | null = null;
  let waiters: Array<() => void> = [];

  let override: { mood: MascotMood; once: boolean; over: boolean } | null = null;
  /** The mood of the place whose cycle has run on this page. */
  let played: MascotMood | null = null;
  let url = "";
  let front: 0 | 1 = 0;
  let loads = 0;
  let cycleTimer = 0;
  let cycleOf = "";

  let fullOpen = false;
  let sayTimer = 0;
  let sayCount = 0;
  let saidAt = 0;
  const lastLine: Partial<Record<LineMoment, string>> = {};
  let greeting = false;
  let greeted = false;
  let arrival: Arrival | null = null;
  /** The answer of a question is on its way: he keeps thinking until its page arrives. */
  let answerTimer = 0;

  const root = () => document.documentElement;
  const phone = () => window.innerWidth < PHONE_WIDTH;
  const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const still = () => phone() || reduced();
  const thinking = () => link.asking || arrival?.href !== undefined;

  // ---- lines -------------------------------------------------------------------------------------

  function pick(moment: LineMoment): string {
    const text = pickLine(moment, lastLine[moment] ?? null, link.facts);
    lastLine[moment] = text;
    return text;
  }

  function say(text: string, options: SayOptions = {}): void {
    if (!text) return;
    saidAt = performance.now();
    window.clearTimeout(sayTimer);
    sayCount += 1;
    link.showLine(text, options.mark, sayCount);
    const ms = options.ms ?? SAY_MS;
    if (ms > 0) sayTimer = window.setTimeout(() => link.hideLine(), ms);
  }

  function sayMoment(moment: LineMoment, options?: SayOptions): string {
    const text = pick(moment);
    say(text, options);
    return text;
  }

  // ---- places ------------------------------------------------------------------------------------

  /** Finds his home on this page and marks every other place, so its own drawing shows again. */
  function findHome(): void {
    const places = Array.from(document.querySelectorAll<HTMLElement>("[data-checky-perch]"));
    const open = places.filter(shown);
    const next = (link.answer ? open.find((place) => place.closest("#answer")) : undefined) ?? open[0] ?? null;
    for (const place of places) place.toggleAttribute("data-checky-extra", place !== next);
    home = next;
  }

  function placeMood(): MascotMood | null {
    const value = home?.dataset.checkyMood;
    return MASCOT_MOODS.find((mood) => mood === value) ?? null;
  }

  function dockBox(): Box {
    const edge = phone() ? 48 : 64;
    return { x: root().clientWidth - DOCK_GAP - edge, y: root().clientHeight - DOCK_GAP - edge, size: edge };
  }

  function elementBox(element: HTMLElement, how: "fill" | "corner" | "on" | "after"): Box | null {
    if (!shown(element)) return null;
    const box = element.getBoundingClientRect();
    if (box.width === 0 || box.height === 0) return null;
    if (how === "after") {
      const line = Array.from(textOf(element).getClientRects()).at(-1);
      const edge = 44;
      // No room behind the text: no place. Beyond the window he would make the page scroll sideways.
      if (!line || line.right + 10 + edge > root().clientWidth - 12) return null;
      return { x: line.right + 10, y: line.top + line.height / 2 - edge / 2, size: edge };
    }
    if (how === "corner") {
      const edge = clamp(size, 40, 72);
      return { x: box.right - edge - 6, y: box.top + 6, size: edge };
    }
    if (how === "on") {
      // His feet overlap the upper edge of the control, so he stands on it and its label stays readable.
      const edge = 44;
      return { x: clamp(box.left + box.width / 2 - edge / 2, 4, root().clientWidth - edge - 4), y: Math.max(4, box.top - edge * 0.68), size: edge };
    }
    const edge = clamp(Math.min(box.width, box.height), 40, 200);
    return { x: box.left + (box.width - edge) / 2, y: box.top + (box.height - edge) / 2, size: edge };
  }

  /** The box of an anchor now. `fixed`: it does not scroll with the page (the dock, a free point). */
  function target(of: Anchor, ignoreAway = false): { box: Box; fixed: boolean } {
    if (of.kind === "point") return { box: { x: of.x, y: of.y, size }, fixed: true };
    if (of.kind !== "dock" && (ignoreAway || !away)) {
      const box = of.kind === "home" ? (home ? elementBox(home, "fill") : null) : elementBox(of.element, of.how);
      if (box) return { box, fixed: false };
    }
    return { box: dockBox(), fixed: true };
  }

  /** More than half of him is outside the window. */
  function outOfView(box: Box): boolean {
    const x = box.x + box.size / 2;
    const y = box.y + box.size / 2;
    return x < 0 || y < 0 || x > root().clientWidth || y > root().clientHeight;
  }

  /** Puts him at his anchor. A place holds him in document coordinates, so he scrolls with the page without script. */
  function stand(): void {
    if (!parts) return;
    const { box, fixed } = target(anchor);
    size = box.size;
    const style = parts.figure.style;
    style.position = fixed ? "fixed" : "absolute";
    style.transform = "";
    style.left = `${box.x + (fixed ? 0 : window.scrollX)}px`;
    style.top = `${box.y + (fixed ? 0 : window.scrollY)}px`;
    style.width = `${box.size}px`;
    style.height = `${box.size}px`;
    placeBubble();
  }

  // ---- drawings ----------------------------------------------------------------------------------

  /** Shows a drawing. The new one loads in the hidden layer and takes over only when it is there. */
  function show(next: string): void {
    if (!parts || next === url) return;
    url = next;
    loads += 1;
    const mine = loads;
    const back = parts.images[front === 0 ? 1 : 0];
    back.onload = () => {
      if (!parts || mine !== loads) return;
      const old = parts.images[front];
      front = front === 0 ? 1 : 0;
      // The very first drawing replaces the one of the place: no fade, or the place would be half empty.
      if (!ready) back.style.transition = "none";
      back.removeAttribute("data-under");
      back.setAttribute("data-on", "");
      old.removeAttribute("data-on");
      // A layer without a drawing yet would show the browser's frame of an empty image.
      if (old.hasAttribute("src")) old.setAttribute("data-under", "");
      window.setTimeout(() => {
        back.style.transition = "";
        if (parts && parts.images[front] !== old) old.removeAttribute("data-under");
      }, 180);
      if (ready) return;
      ready = true;
      root().dataset.checky = "on";
      parts.figure.setAttribute("data-ready", "");
      if (greeting) say(pick(greetingMoment(new Date().getHours())));
    };
    back.src = next;
  }

  /** Picks the drawing for what he does now: walk, thinking, a mood someone set, or the mood of his place. */
  function draw(): void {
    if (!parts) return;
    let mood: MascotMood;
    let animate = true;
    let endless = false;
    if (walking) {
      mood = "walk";
      endless = true;
    } else if (thinking()) {
      mood = "thinking";
      endless = true;
    } else if (override) {
      mood = override.mood;
      animate = !override.over;
    } else {
      mood = placeMood() ?? "calm";
      animate = played !== mood;
    }
    show(mascotSrc(DEFAULT_MASCOT_VARIANT, mood, !animate || reduced()));
    if (!animate || endless) {
      window.clearTimeout(cycleTimer);
      cycleOf = "";
      return;
    }
    // This cycle runs already: another call must not make it longer.
    if (cycleOf === mood) return;
    window.clearTimeout(cycleTimer);
    cycleOf = mood;
    cycleTimer = window.setTimeout(() => {
      cycleOf = "";
      if (!override) played = mood;
      else if (override.mood !== mood) return;
      else if (override.once) override = null;
      else override.over = true;
      draw();
    }, mood !== "waving" ? CYCLE_MS : override ? WAVE_MS : WAVE_AND_POINT_MS);
  }

  function setMood(mood: MascotMood | null, options: { once?: boolean } = {}): void {
    override = mood ? { mood, once: options.once === true, over: false } : null;
    cycleOf = "";
    draw();
  }

  function effect(name: "wiggle" | "squash" | "hop" | "pop" | null): void {
    if (!parts) return;
    const body = parts.body;
    if (name === null) {
      if (body.dataset.effect === "wiggle") delete body.dataset.effect;
      return;
    }
    if (still()) return;
    delete body.dataset.effect;
    // Reading the box lets the browser see the attribute go, so the same motion starts again.
    void body.offsetWidth;
    body.dataset.effect = name;
  }

  function onEffectEnd(): void {
    if (parts && parts.body.dataset.effect !== "wiggle") delete parts.body.dataset.effect;
  }

  // ---- motion ------------------------------------------------------------------------------------

  function settle(): void {
    if (walking || pressing) return;
    const list = waiters;
    waiters = [];
    for (const done of list) done();
  }

  function settled(): Promise<void> {
    if (!walking && !pressing) return Promise.resolve();
    return new Promise((resolve) => waiters.push(resolve));
  }

  function stopWalk(): void {
    endWalk?.();
  }

  /**
   * Walks from where he is on the screen to an anchor. The target is read again on every frame, so a
   * scroll or a layout change during the walk is harmless. Resolves on arrival, or when another
   * motion takes over.
   */
  function walk(to: Anchor, options: { maxMs?: number; hop?: boolean } = {}): Promise<void> {
    stopWalk();
    anchor = to;
    const figure = parts?.figure;
    if (!figure || !ready || still()) {
      stand();
      draw();
      settle();
      return Promise.resolve();
    }
    const now = figure.getBoundingClientRect();
    const from: Box = { x: now.left, y: now.top, size: now.width };
    const first = target(to).box;
    const distance = Math.hypot(first.x - from.x, first.y - from.y);
    if (distance < 8 && Math.abs(first.size - from.size) < 4) {
      stand();
      draw();
      settle();
      return Promise.resolve();
    }
    const ms = Math.min(options.maxMs ?? 1100, clamp(350 + distance * 0.7, 350, 1100));
    walking = true;
    parts?.face.toggleAttribute("data-flip", first.x < from.x - 8);
    draw();
    return new Promise<void>((resolve) => {
      const started = performance.now();
      const stop = () => {
        cancelAnimationFrame(frame);
        walking = false;
        endWalk = null;
        parts?.face.removeAttribute("data-flip");
        resolve();
      };
      endWalk = stop;
      const step = (time: number) => {
        const t = clamp((time - started) / ms, 0, 1);
        const e = ease(t);
        const goal = target(anchor).box;
        size = from.size + (goal.size - from.size) * e;
        const style = figure.style;
        style.position = "fixed";
        style.left = "0";
        style.top = "0";
        const x = from.x + (goal.x - from.x) * e;
        const y = from.y + (goal.y - from.y) * e;
        style.transform = `translate3d(${x}px, ${y}px, 0)`;
        style.width = `${size}px`;
        style.height = `${size}px`;
        carryBubble(x, y);
        if (t < 1) {
          frame = requestAnimationFrame(step);
          return;
        }
        stop();
        stand();
        if (options.hop !== false) effect("hop");
        draw();
        settle();
        watchView();
      };
      // The first frame now, so he never shows at the window corner between two paints.
      step(started);
    });
  }

  function toAnchor(spot: CheckySpot, options: SpotOptions = {}): Anchor {
    if (spot === "home") return { kind: "home" };
    if (spot === "dock") return { kind: "dock" };
    if (spot instanceof HTMLElement) return { kind: "element", element: spot, how: options.corner ? "corner" : "fill" };
    return { kind: "point", x: spot.x, y: spot.y };
  }

  function walkTo(spot: CheckySpot, options?: SpotOptions): Promise<void> {
    away = false;
    return walk(toAnchor(spot, options));
  }

  function park(spot: CheckySpot, options?: SpotOptions): void {
    stopWalk();
    away = false;
    anchor = toAnchor(spot, options);
    stand();
    draw();
    settle();
    watchView();
  }

  function hold(point: { x: number; y: number } | null): void {
    if (!point) {
      held = false;
      settle();
      return;
    }
    stopWalk();
    pressCount += 1;
    pressing = false;
    held = true;
    away = false;
    anchor = { kind: "point", x: point.x, y: point.y };
    stand();
  }

  /**
   * Walks to a control, hops on it, the control flashes, then `act` runs or its real click() is sent.
   * `maxMs` bounds the walk of a lead, where the click of the user waits for him.
   */
  async function press(control: HTMLElement, options: { maxMs?: number; act?: () => void } = {}): Promise<void> {
    pressCount += 1;
    const mine = pressCount;
    pressing = true;
    window.clearTimeout(returnTimer);
    // Where he stood before: he goes back there when the control opens no new page.
    const back: Anchor = anchor.kind === "element" && anchor.how === "on" ? { kind: "home" } : anchor;
    if (parts && ready && !still()) {
      control.scrollIntoView({ block: "nearest", inline: "nearest" });
      const goal = elementBox(control, "on");
      const now = parts.figure.getBoundingClientRect();
      // A line someone just said (the tour's "Next stop.") keeps the word, also over his "Boop.".
      const spoken = performance.now() - saidAt <= 800;
      if (!spoken && goal && Math.hypot(goal.x - now.left, goal.y - now.top) > 40) sayMoment("lead");
      away = false;
      await walk({ kind: "element", element: control, how: "on" }, { maxMs: options.maxMs, hop: false });
      if (mine !== pressCount) return;
      effect("hop");
      if (!spoken) say(pick("press"), { ms: 1200 });
    }
    control.setAttribute("data-checky-pressed", "");
    await sleep(still() ? 200 : PRESS_MS);
    control.removeAttribute("data-checky-pressed");
    if (mine !== pressCount) return;
    pressing = false;
    const leaves = options.act !== undefined || leadsAway(control);
    if (leaves) link.markLed();
    if (options.act) options.act();
    else {
      passing = control;
      try {
        // A Radix tab opens on mouse down, not on click, so a tab gets both.
        if (control.getAttribute("role") === "tab") control.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0 }));
        control.click();
      } finally {
        passing = null;
      }
    }
    // A tab or a button opens nothing new: he goes back to where he stood. A page that never comes: the same, later.
    returnTimer = window.setTimeout(
      () => {
        if (anchor.kind !== "element" || anchor.element !== control || walking || pressing || held) return;
        // That place is out of the window (the page scrolled to the control): the dock, not a walk out of sight.
        away = outOfView(target(back, true).box);
        void walk(back);
      },
      leaves ? 5000 : 700,
    );
    settle();
  }

  /**
   * Leads a click on a control with data-checky-go. With a named target on this page he walks into its
   * corner and points; else he presses the control, and says where he is when its page has arrived.
   */
  function lead(control: HTMLElement): void {
    const name = control.getAttribute("data-checky-go");
    const spot = name ? document.querySelector<HTMLElement>(`[data-checky-target="${CSS.escape(name)}"]`) : null;
    if (spot && shown(spot)) {
      closeBubble();
      spot.scrollIntoView({ block: "nearest", behavior: still() ? "auto" : "smooth" });
      if (!still()) sayMoment("lead");
      away = false;
      void walk({ kind: "element", element: spot, how: "corner" }).then(() => {
        if (anchor.kind === "element" && anchor.element === spot) say(spot.dataset.checkySay || pick("arrive"), { mark: MARK_BOARD });
      });
      return;
    }
    if (leadsAway(control)) arrival = { mark: MARK_BOARD, scroll: false };
    void press(control, { maxMs: PRESS_MS });
  }

  /** Whether he leads a click on this control now. Without motion a plain link just opens. */
  function leads(control: HTMLElement): boolean {
    if (!ready || passing === control) return false;
    if (!still()) return true;
    const name = control.getAttribute("data-checky-go");
    return name !== null && name !== "" && document.querySelector(`[data-checky-target="${CSS.escape(name)}"]`) !== null;
  }

  // ---- his place in the window -------------------------------------------------------------------

  /** His place left the window: after 400 ms he hops to the dock. It is back: he hops home. */
  function checkView(): void {
    viewTimer = 0;
    if (!parts || !ready || walking || pressing || held || fullOpen) return;
    const place = target(anchor, true);
    if (place.fixed) return;
    if (!outOfView(place.box)) {
      outSince = 0;
      if (!away) return;
      away = false;
      stand();
      effect("pop");
      return;
    }
    if (away) return;
    if (outSince === 0) outSince = performance.now();
    const waited = performance.now() - outSince;
    if (waited < AWAY_MS) {
      viewTimer = window.setTimeout(checkView, AWAY_MS - waited + 10);
      return;
    }
    outSince = 0;
    away = true;
    stand();
    effect("pop");
  }

  /** One timer for a burst of scroll events: the handler itself only arms it. */
  function watchView(): void {
    if (viewTimer === 0) viewTimer = window.setTimeout(checkView, 100);
  }

  /** The layout changed: his place may have moved, closed or opened. */
  function relayout(): void {
    if (!parts) return;
    const before = home;
    findHome();
    if (walking || held) return;
    // The place he was put on is gone or hidden: back to his home, or the dock.
    if (anchor.kind === "element" && !shown(anchor.element)) anchor = { kind: "home" };
    if (ready && !pressing && anchor.kind === "home" && home !== before) void walk({ kind: "home" });
    else stand();
    draw();
    watchView();
  }

  /**
   * Watches the body and the main part of this page. In a window higher than the page the body keeps
   * its height when a tab or a fold moves the content; the main part does not.
   */
  function observe(): void {
    if (!observer) return;
    observer.disconnect();
    observer.observe(document.body);
    const main = document.querySelector("main");
    if (main) observer.observe(main);
  }

  /** The spot behind the headline of the page, or his home when nothing is free there. */
  function headline(): Anchor {
    const title = document.querySelector<HTMLElement>("main h1");
    const box = title ? elementBox(title, "after") : null;
    if (!title || !box || outOfView(box)) return { kind: "home" };
    return covered({ x: box.x, y: box.y, w: box.size, h: box.size }) > 0 ? { kind: "home" } : { kind: "element", element: title, how: "after" };
  }

  /** A page arrived. The first one of this mount: he is in his place. Later: he walks there from where he is. */
  function routeChanged(): void {
    if (!parts) return;
    observe();
    window.clearTimeout(returnTimer);
    window.clearTimeout(answerTimer);
    // The user went somewhere else while Checky was on his way to a control: that press is off, and
    // so is the line for its arrival. The answer of a question is still announced.
    const cancelled = pressing;
    pressCount += 1;
    pressing = false;
    let here = cancelled && arrival?.href === undefined ? null : arrival;
    arrival = null;
    away = false;
    outSince = 0;
    played = null;
    findHome();
    if (held) return;
    if (link.page.visit === 0) {
      anchor = { kind: "home" };
      if (link.page.first && !greeted) {
        greeted = true;
        greeting = true;
        override = { mood: "waving", once: true, over: false };
        if (ready) say(pick(greetingMoment(new Date().getHours())));
      }
      stand();
      draw();
      watchView();
      return;
    }
    override = null;
    cycleOf = "";
    fullOpen = false;
    // The user went to another page before the answer came, so its redirect was dropped.
    const missed = here?.href !== undefined && !isHere(here.href) ? here.missed : undefined;
    if (missed) here = null;
    // He led here and the page offers no place: he stands behind its headline, so his line points at something.
    const to: Anchor = here && !here.scroll && !home ? headline() : { kind: "home" };
    if (here?.scroll) showAnswer();
    else if (outOfView(target(to, true).box)) away = true;
    const visit = link.page.visit;
    void walk(to).then(() => {
      if (link.page.visit !== visit) return;
      if (here) say(pick("arrive"), { mark: here.mark });
      missed?.();
    });
  }

  /**
   * Scrolls the answer into view. His home may leave the window with that scroll (no place inside
   * the answer): then he goes to the dock at once, not after a walk out of the window.
   */
  function showAnswer(): void {
    const card = document.getElementById("answer");
    if (!card) return;
    const before = window.scrollY;
    const place = target({ kind: "home" }, true);
    // Where the scroll ends is known only after it, so it is done at once, measured, and then shown smoothly.
    card.scrollIntoView({ block: "start", behavior: "instant" });
    const moved = window.scrollY - before;
    away = !place.fixed && outOfView({ ...place.box, y: place.box.y - moved });
    if (moved === 0 || still()) return;
    window.scrollTo({ top: before, behavior: "instant" });
    card.scrollIntoView({ block: "start", behavior: "smooth" });
  }

  /** The answer of a question is at `href`. He thinks on until its page arrives; `missed` runs when it never does. */
  function answerComes(href: string, startedVisit: number, missed: () => void): void {
    window.clearTimeout(answerTimer);
    if (isHere(href)) {
      // The page was faster than the call of the action.
      arrival = null;
      findHome();
      showAnswer();
      void walk({ kind: "home" }).then(() => say(pick("arrive"), { mark: MARK_MODEL }));
      return;
    }
    // He is on another page than the one the question came from: Next has dropped the redirect.
    if (link.page.visit !== startedVisit) {
      // He may still walk to his place there: he says it on arrival, so the bubble does not ride along.
      void settled().then(missed);
      return;
    }
    arrival = { mark: MARK_MODEL, scroll: true, href, missed };
    draw();
    answerTimer = window.setTimeout(() => {
      if (arrival?.href !== href) return;
      arrival = null;
      draw();
      missed();
    }, ANSWER_WAIT_MS);
  }

  // ---- bubbles -----------------------------------------------------------------------------------

  /** The thing he points at: the box he stands in or on. A bubble keeps clear of it. */
  function pointsAt(): DOMRect | null {
    if (away) return null;
    let element: Element | null = null;
    if (anchor.kind === "home") element = home?.parentElement ?? null;
    else if (anchor.kind === "element") element = anchor.how === "fill" ? anchor.element.parentElement : anchor.element;
    if (!element || !shown(element)) return null;
    // Behind a headline he points at its text: the box of the heading reaches under him.
    const box = anchor.kind === "element" && anchor.how === "after" ? textOf(element).getBoundingClientRect() : element.getBoundingClientRect();
    return box.width * box.height > 0.5 * root().clientWidth * root().clientHeight ? null : box;
  }

  /**
   * Places the open bubble next to him: toward the side of the window that is free, clear of him and
   * of the thing he points at, and always inside the window.
   */
  function placeBubble(): void {
    if (!parts || !bubble) return;
    const figure = parts.figure.getBoundingClientRect();
    const w = bubble.offsetWidth;
    const h = bubble.offsetHeight;
    const vw = root().clientWidth;
    const vh = root().clientHeight;
    const pad = 12;
    const gap = 12;
    const cx = figure.left + figure.width / 2;
    const cy = figure.top + figure.height / 2;
    const avoid = pointsAt();
    // The bar holds the navigation and the theme switch: a bubble over it hides what the user reaches for.
    const bar = document.querySelector("header")?.getBoundingClientRect() ?? null;
    // He stands inside the thing he points at (a callout): the bubble goes beyond its edge, not only his.
    const inside = avoid !== null && cx >= avoid.left && cx <= avoid.right && cy >= avoid.top && cy <= avoid.bottom;
    const block = inside && avoid ? avoid : figure;
    const alongX = clamp(figure.left - 6, pad, vw - w - pad);
    const alongY = clamp(cy - h / 2, pad, vh - h - pad);
    const options = [
      { side: "top", x: alongX, y: block.top - gap - h },
      { side: "bottom", x: alongX, y: block.bottom + gap },
      { side: "top", x: alongX, y: figure.top - gap - h },
      { side: "bottom", x: alongX, y: figure.bottom + gap },
      { side: "left", x: figure.left - gap - w, y: alongY },
      { side: "right", x: figure.right + gap, y: alongY },
      { side: "left", x: block.left - gap - w, y: alongY },
      { side: "right", x: block.right + gap, y: alongY },
    ];
    let best = options[0];
    let bestCost = Number.POSITIVE_INFINITY;
    // A line of his own at an answer: above him is its heading, below him its text. The line goes
    // behind the sentence he says there when that row is free, so it covers nothing.
    const said = inside && link.answer && anchor.kind === "home" && bubble.classList.contains("checky-say") ? home?.nextElementSibling?.getBoundingClientRect() : undefined;
    if (said && said.right + gap + w + pad <= Math.min(block.right, vw) && covered({ x: said.right + gap, y: alongY, w, h }) === 0) {
      best = { side: "right", x: said.right + gap, y: alongY };
      bestCost = 0;
    }
    options.forEach((option, order) => {
      option.x = clamp(option.x, pad, vw - w - pad);
      option.y = clamp(option.y, pad, vh - h - pad);
      const rect = { x: option.x, y: option.y, w, h };
      const reach = Math.hypot(Math.max(rect.x - cx, 0, cx - rect.x - w), Math.max(rect.y - cy, 0, cy - rect.y - h));
      // In square pixels: over him counts most, then the thing he points at and the bar, then page content.
      // His weight beats a whole bubble of content: a wide bubble (phone) must never lie on him.
      const cost = overlap(rect, figure) * 400 + overlap(rect, avoid) + overlap(rect, bar) + covered(rect) * w * h * 0.5 + reach * 40 + order;
      if (cost < bestCost) {
        best = option;
        bestCost = cost;
      }
    });
    if (!best) return;
    const x = Math.round(best.x);
    const y = Math.round(best.y);
    bubble.style.left = `${x - figure.left}px`;
    bubble.style.top = `${y - figure.top}px`;
    bubbleAt = { dx: x - figure.left, dy: y - figure.top };
    const tail = best.side === "top" || best.side === "bottom" ? clamp(cx - x - 6, 14, w - 26) : clamp(cy - y - 6, 14, h - 26);
    bubble.style.setProperty("--checky-tail", `${tail}px`);
    bubble.dataset.side = best.side;
  }

  /** The bubble goes with him while he walks (his corner is at x, y). This keeps it inside the window on the way. */
  function carryBubble(x: number, y: number): void {
    if (!bubble || !bubbleAt) return;
    bubble.style.left = `${clamp(x + bubbleAt.dx, 12, root().clientWidth - bubble.offsetWidth - 12) - x}px`;
    bubble.style.top = `${clamp(y + bubbleAt.dy, 12, root().clientHeight - bubble.offsetHeight - 12) - y}px`;
  }

  function setBubble(element: HTMLElement | null): void {
    if (element === bubble) return;
    bubble = element;
    placeBubble();
  }

  function openBubble(scene?: BubbleScene, options: { focus?: boolean } = {}): void {
    if (!parts) return;
    // Called while his place is out of the window: he comes to the dock first.
    if (!walking && !held && !away) {
      const place = target(anchor, true);
      if (!place.fixed && outOfView(place.box)) {
        away = true;
        stand();
        effect("pop");
      }
    }
    fullOpen = true;
    link.openFull(scene, options.focus === true);
  }

  function closeBubble(): void {
    fullOpen = false;
    link.closeFull();
    watchView();
  }

  // ---- React side --------------------------------------------------------------------------------

  function mount(figure: HTMLElement | null): void {
    if (!figure) {
      unmount();
      return;
    }
    const button = figure.querySelector<HTMLButtonElement>(".checky-btn");
    const body = figure.querySelector<HTMLElement>(".checky-body");
    const face = figure.querySelector<HTMLElement>(".checky-face");
    const images = figure.querySelectorAll<HTMLImageElement>(".checky-img");
    const [one, two] = images;
    if (!button || !body || !face || !one || !two) return;
    parts = { figure, button, body, face, images: [one, two] };
    body.addEventListener("animationend", onEffectEnd);
    window.addEventListener("resize", relayout);
    window.addEventListener("scroll", watchView, { passive: true });
    observer = new ResizeObserver(relayout);
    observe();
    if (ready) root().dataset.checky = "on";
  }

  function unmount(): void {
    stopWalk();
    for (const timer of [sayTimer, cycleTimer, viewTimer, returnTimer, answerTimer]) window.clearTimeout(timer);
    viewTimer = 0;
    cycleOf = "";
    observer?.disconnect();
    observer = null;
    window.removeEventListener("resize", relayout);
    window.removeEventListener("scroll", watchView);
    parts?.body.removeEventListener("animationend", onEffectEnd);
    // Without him the places show their own drawings again.
    delete root().dataset.checky;
    parts = null;
  }

  function sync(next: StageLink): void {
    const changed = next.asking !== link.asking;
    link = next;
    if (!changed) return;
    // A question has the drawing from its start: what a reaction showed before is over.
    if (next.asking) override = null;
    draw();
  }

  const api: CheckyApi = {
    element: () => parts?.button ?? null,
    page: () => link.page,
    info: () => link.info,
    placeMood,
    busy: () => walking || pressing || held,
    asking: thinking,
    bubbleOpen: () => fullOpen,
    still,
    say,
    sayMoment,
    openBubble,
    closeBubble,
    setMood,
    walkTo,
    press: (control) => press(control),
    settled,
    hold,
    park,
    effect,
  };

  return {
    api,
    mount,
    sync,
    routeChanged,
    setBubble,
    placeBubble,
    pick,
    press,
    lead,
    leads,
    answerComes,
    /** He says where he is when the next page has arrived. */
    arriveWith: (mark: string, scroll: boolean) => {
      arrival = { mark, scroll };
    },
    ready: () => ready,
    /** The time of an event. Never called while React renders. */
    now: () => Date.now(),
    count: () => {
      sayCount += 1;
      return sayCount;
    },
  };
}

interface SmallLine {
  text: string;
  mark?: string;
  count: number;
}

interface FullBubble {
  count: number;
  scene?: BubbleScene;
  focus: boolean;
  line: string;
  mark?: string;
  placeholder: string;
  /** "Graph" and "Code" as far as the page has them, as tabs or as sections. */
  tabs: string[];
  /** The page shows the navigation, so the tour can start from it (a missing page has none). */
  nav: boolean;
}

interface AskRun {
  line: string;
  longLine: string;
  startedAt: number;
}

const TAB_CHIPS = ["Graph", "Code"] as const;
/** A mouse click on him waits this long for a second one: a double click pets him and opens nothing. */
const PET_WAIT_MS = 200;

/** The tab of the page whose name starts with `name` (a count may follow the name). */
function findTab(name: string): HTMLElement | null {
  const wanted = name.toLowerCase();
  return (
    Array.from(document.querySelectorAll<HTMLElement>('[role="tab"]')).find(
      (tab) => shown(tab) && (tab.textContent ?? "").trim().toLowerCase().startsWith(wanted),
    ) ?? null
  );
}

/** The finding page shows the graph and the code as sections of one page (#overview and #code), no longer as tabs. */
const SECTION_OF: Record<(typeof TAB_CHIPS)[number], string> = { Graph: "overview", Code: "code" };

/** The section of the finding page for a chip, or null. A missing graph or code is a short note with the same id, not a section. */
function findSection(name: (typeof TAB_CHIPS)[number]): HTMLElement | null {
  const element = document.getElementById(SECTION_OF[name]);
  return element instanceof HTMLElement && element.tagName === "SECTION" && shown(element) ? element : null;
}

function shortLabel(text: string): string {
  return text.length > 48 ? `${text.slice(0, 47).trimEnd()}…` : text;
}

const never = () => () => {};

interface CompanionProps {
  /** The repositories of the export, for the chips of the start page. */
  repos: readonly { name: string; displayName: string }[];
}

/**
 * Checky, the companion: one Checky for the whole dashboard, drawn over the page. He stands in the
 * place a page offers him, walks when the page changes, leads to controls and answers questions.
 */
export function Companion({ repos }: CompanionProps) {
  const pathname = usePathname();
  // He needs the window, so the server and the first render of the browser draw nothing.
  const inBrowser = useSyncExternalStore(
    never,
    () => true,
    () => false,
  );
  // The login page has its own Checky, walking on the letters.
  if (!inBrowser || pathname === "/login") return null;
  return <CheckyOnStage repos={repos} />;
}

function CheckyOnStage({ repos }: CompanionProps) {
  const pathname = usePathname();
  const search = useSearchParams();
  const router = useRouter();
  const persona = parsePersona(search.get(PERSONA_PARAM));
  const answer = search.get("answer");
  const routeKey = `${pathname}?${answer ?? ""}`;

  const [stage] = useState(createStage);
  const [sessionFirst] = useState(firstOfSession);
  const [route, setRoute] = useState({ key: routeKey, visit: 0, led: false });
  const [ledNext, setLedNext] = useState(false);
  const [small, setSmall] = useState<SmallLine | null>(null);
  const [full, setFull] = useState<FullBubble | null>(null);
  const [live, setLive] = useState("");
  const [loaded, setLoaded] = useState<CheckyInfo | null>(null);
  const [text, setText] = useState("");
  const [ask, setAsk] = useState<AskRun | null>(null);
  const [seconds, setSeconds] = useState(0);
  const [failure, setFailure] = useState<{ line: string; error: string } | null>(null);
  const [busyLine, setBusyLine] = useState<string | null>(null);
  const figureRef = useRef<HTMLDivElement>(null);
  const openTimer = useRef(0);
  // The small and the full bubble are never shown together, so one ref holds the open one.
  const bubbleRef = useRef<HTMLDivElement>(null);
  // The field of the top bar when it opened the bubble: Escape gives the focus back to it, not to Checky.
  const openerRef = useRef<HTMLElement | null>(null);

  // A page arrived: count it, and close what he said on the last one.
  if (route.key !== routeKey) {
    setRoute({ key: routeKey, visit: route.visit + 1, led: ledNext });
    setLedNext(false);
    setSmall(null);
    setFull(null);
    setFailure(null);
  }

  const { repo, view } = useMemo(() => viewOf(pathname), [pathname]);
  const page = useMemo<CheckyPage>(
    () => ({ pathname, repo, view, visit: route.visit, first: sessionFirst && route.visit === 0, led: route.led }),
    [pathname, repo, view, route.visit, route.led, sessionFirst],
  );
  const info = repo !== null && loaded?.repo === repo ? loaded : null;
  const name = info?.displayName ?? repos.find((entry) => entry.name === repo)?.displayName ?? repo ?? "";
  const running = ask !== null;
  const open = full !== null;
  const { api } = stage;

  const openFull = (scene: BubbleScene | undefined, focus: boolean) => {
    let line = scene?.text ?? "";
    if (!scene) {
      if (info && !info.canAsk) line = stage.pick("noRight");
      else if (view === "start") line = stage.pick("start");
      else if (api.placeMood() === "confused") line = stage.pick("missing");
      // A repository without a briefing shows its overview there: the line about the briefing would be wrong.
      else if (view === "briefing" && info?.briefing === false) line = stage.pick("open");
      else line = PAGE_LINES[view] || stage.pick("open");
    }
    setSmall(null);
    setFull({
      count: stage.count(),
      scene,
      focus,
      line,
      mark: scene?.mark,
      placeholder: stage.pick("open"),
      tabs: view === "finding" ? TAB_CHIPS.filter((tab) => findTab(tab) !== null || findSection(tab) !== null) : [],
      nav: Array.from(document.querySelectorAll("[data-checky-nav]")).some(shown),
    });
    setLive(scene?.mark ? `${line} ${scene.mark}` : line);
  };

  const closeFull = () => {
    setFull(null);
    setFailure(null);
    setBusyLine(null);
    // The next bubble may open by itself (a tour stop): Escape there gives the focus to Checky.
    openerRef.current = null;
  };

  const showLine = (line: string, mark: string | undefined, count: number) => {
    setLive(mark ? `${line} ${mark}` : line);
    // With the full bubble open the line is said there. A scene (a stop of the tour) keeps its own text.
    if (api.bubbleOpen()) setFull((current) => (current && !current.scene ? { ...current, line, mark } : current));
    else setSmall({ text: line, mark, count });
  };

  useLayoutEffect(() => {
    stage.mount(figureRef.current);
    return () => stage.mount(null);
  }, [stage]);

  // Every render hands the stage what it needs, before the effect below tells it about a new page.
  useLayoutEffect(() => {
    stage.setBubble(bubbleRef.current);
    stage.sync({
      page,
      info,
      asking: running,
      answer: answer !== null,
      facts: { repo: name || undefined, repos: repos.length, stops: info?.tour.length },
      showLine,
      hideLine: () => setSmall(null),
      openFull,
      closeFull,
      markLed: () => setLedNext(true),
    });
  });

  // A layout effect, so his walk has started before the effects of the parts ask whether he has settled.
  useLayoutEffect(() => {
    stage.routeChanged();
  }, [stage, page]);

  const life = useCheckyLife(api, page);
  const drag = useCheckyDrag(api);
  const tour = useCheckyTour(api, page);

  // The greeting is said on the first page of a browser session only.
  useEffect(() => {
    try {
      window.sessionStorage.setItem(GREETED_KEY, "1");
    } catch {
      // no storage: he greets on every load
    }
  }, []);

  // The facts for his chips.
  useEffect(() => {
    if (repo === null) return;
    let wanted = true;
    fetch(`/api/${encodeURIComponent(repo)}/checky?${PERSONA_PARAM}=${persona}`)
      .then((response) => (response.ok ? (response.json() as Promise<CheckyInfo>) : null))
      .then((data) => {
        if (wanted) setLoaded(data);
      })
      // A failed fetch is "no info": he still stands, walks and leads.
      .catch(() => {
        if (wanted) setLoaded(null);
      });
    return () => {
      wanted = false;
    };
  }, [repo, persona]);

  const startedAt = ask?.startedAt;
  useEffect(() => {
    if (startedAt === undefined) return;
    const timer = window.setInterval(() => setSeconds(Math.round((Date.now() - startedAt) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [startedAt]);

  // Clicks he takes over: the "Ask Checky" field of the top bar opens his bubble, and he leads a click
  // on a control with data-checky-go. In the capture phase of the window, so it runs before the link.
  useEffect(() => {
    const onClick = (event: MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const control = event.target instanceof Element ? event.target.closest<HTMLElement>("[data-checky-go], [data-checky-ask]") : null;
      if (!control || !stage.ready()) return;
      if (control.hasAttribute("data-checky-ask")) {
        // Without his data the bubble has no question field: then the field stays the link to the Ask page.
        if (!info) return;
        event.preventDefault();
        event.stopPropagation();
        openerRef.current = control;
        api.openBubble(undefined, { focus: true });
        return;
      }
      if (!stage.leads(control)) return;
      // The click is held: he presses the control, then its real click goes through once.
      event.preventDefault();
      event.stopPropagation();
      stage.lead(control);
    };
    window.addEventListener("click", onClick, true);
    return () => window.removeEventListener("click", onClick, true);
  }, [stage, api, info]);

  // The full bubble closes on Escape and on a click outside.
  useEffect(() => {
    if (!open) return;
    const onDown = (event: PointerEvent) => {
      const target = event.target;
      // A click on the field of the top bar opens the bubble again at once: closing first would only flicker.
      if (target instanceof Element && target.closest(".checky-figure, [data-checky-ask]")) return;
      api.closeBubble();
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      const inside = document.activeElement?.closest(".checky-figure") != null;
      const opener = openerRef.current;
      api.closeBubble();
      if (inside) (opener?.isConnected ? opener : api.element())?.focus({ preventScroll: true });
    };
    document.addEventListener("pointerdown", onDown, true);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown, true);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, api]);

  const lineShown = full?.scene ? full.line : ask ? (busyLine ?? (seconds >= 12 ? ask.longLine : ask.line)) : failure ? failure.line : (full?.line ?? "");

  // The size of a bubble changes with its text, so it is placed again. Not on every render: a bubble
  // that the user scrolled along with must not jump while he types.
  useLayoutEffect(() => {
    stage.placeBubble();
  }, [stage, small?.count, full?.count, lineShown, failure, info]);

  /** He says where the answer is when the redirect to it never reached this window. */
  const offerAnswer = (href: string) => {
    api.openBubble({
      text: stage.pick("answerReady"),
      mark: MARK_MODEL,
      field: false,
      chips: [
        {
          id: "answer",
          label: "Show the answer",
          run: () => {
            api.closeBubble();
            stage.arriveWith(MARK_MODEL, true);
            router.push(href);
          },
        },
      ],
    });
  };

  const sendQuestion = (question: string) => {
    if (repo === null) return;
    // A scene with a field (the end of the tour) keeps its own text. From a question on the bubble is
    // the usual one, so it shows the asking line, the seconds and a failure.
    setFull((current) => (current?.scene ? { ...current, scene: undefined, mark: undefined } : current));
    if (ask) {
      const line = stage.pick("busy");
      setBusyLine(line);
      setLive(line);
      window.setTimeout(() => setBusyLine(null), 2500);
      return;
    }
    const run: AskRun = { line: stage.pick("asking"), longLine: stage.pick("askingLong"), startedAt: stage.now() };
    const startedVisit = route.visit;
    setAsk(run);
    setSeconds(0);
    setFailure(null);
    setLive(run.line);
    const form = new FormData();
    form.set("question", question);
    form.set("persona", persona);
    // Not inside a transition of this component: React would hold every navigation back until the
    // answer is there (seen in the browser), and the user is free to read on while Checky thinks.
    // Next starts its own transition for the call, so the redirect to the answer still works.
    void (async () => {
      let error: string | null = null;
      let href: string | null = null;
      try {
        // The action comes back only when it failed: on success it redirects, and Next rejects the call.
        error = (await askQuestion(repo, NO_ANSWER, form)).error ?? "The command returned no answer.";
      } catch (thrown) {
        href = redirectTarget(thrown);
        // The connection can break after the server took the question, so he does not say "ask again".
        if (!href) error = "I could not confirm that the question arrived. Look at all questions before you ask again.";
      }
      setAsk(null);
      if (href) {
        const to = href;
        setText("");
        // The page of the answer comes next: closed now, the bubble never shows the line of the old page in between.
        api.closeBubble();
        stage.answerComes(to, startedVisit, () => offerAnswer(to));
        return;
      }
      const line = stage.pick("failed");
      setFailure({ line, error: error ?? "" });
      api.setMood("oops", { once: true });
      if (!api.bubbleOpen()) api.openBubble();
      // After the bubble opened: its page line must not take the word from the failure.
      setLive(`${line} ${error ?? ""}`);
    })();
  };

  const submit = () => {
    const typed = text.trim();
    if (!typed) return;
    const items = Array.from(document.querySelectorAll<HTMLElement>("[data-checky-nav]"))
      .filter(shown)
      .map((element) => ({ id: element.dataset.checkyNav ?? "", label: element.textContent ?? "", element }));
    const item = matchView(typed, items);
    if (!item) {
      sendQuestion(typed);
      return;
    }
    // A view name: he says a lead line on the way and presses its navigation item.
    setText("");
    api.closeBubble();
    void api.press(item.element);
  };

  /** A chip of the usual bubble: the bubble closes, then he acts. */
  const chip = (id: string, label: string, run: () => void, title?: string): BubbleChip => ({
    id,
    label,
    title,
    run: () => {
      api.closeBubble();
      run();
    },
  });

  const usualChips = (): BubbleChip[] => {
    const chips: BubbleChip[] = [];
    if (view === "start") {
      for (const entry of repos) {
        chips.push(
          chip(`repo-${entry.name}`, entry.displayName, () => {
            const links = Array.from(document.querySelectorAll<HTMLElement>(`main a[href="/${CSS.escape(entry.name)}"], main a[href^="/${CSS.escape(entry.name)}?"]`)).filter(shown);
            // Other links of the start page lead to the repository too; its card is the one with a heading.
            const card = links.find((link) => link.querySelector("h3") !== null) ?? links[0];
            if (card) void api.press(card);
          }),
        );
      }
      return chips;
    }
    if (repo === null || !info) return chips;
    const fixFirst = info.fixFirst;
    if (view === "briefing" && fixFirst) {
      chips.push(
        chip(
          "show",
          "Show me",
          () => {
            const go = Array.from(document.querySelectorAll<HTMLElement>("main [data-checky-go]")).find(shown);
            if (go) {
              stage.lead(go);
              return;
            }
            // The page names no control for it: he hops on "Findings" and the finding opens.
            const item = document.querySelector<HTMLElement>('[data-checky-nav="findings"]');
            stage.arriveWith(MARK_BOARD, false);
            const act = () => router.push(withPersona(fixFirst.href, persona));
            if (item && shown(item)) void stage.press(item, { act });
            else act();
          },
          fixFirst.title,
        ),
      );
    }
    for (const tab of full?.tabs ?? []) {
      chips.push(
        chip(`tab-${tab}`, tab, () => {
          const element = findTab(tab);
          if (element) {
            void api.press(element);
            return;
          }
          // A section: he walks into its top right corner while the page scrolls to it, and points.
          const section = findSection(tab as (typeof TAB_CHIPS)[number]);
          if (!section) return;
          section.scrollIntoView({ block: "start", behavior: api.still() ? "auto" : "smooth" });
          void api.walkTo(section, { corner: true }).then(() => api.sayMoment("arrive", { mark: MARK_BOARD }));
        }),
      );
    }
    for (const saved of info.saved.slice(0, 3)) {
      chips.push(
        chip(
          `saved-${saved.answerId}`,
          shortLabel(saved.text),
          () => {
            const href = withPersona(`/${repo}/ask?answer=${encodeURIComponent(saved.answerId)}`, persona);
            // The answer is open already: he only walks to it.
            if (view === "ask" && answer === saved.answerId) stage.answerComes(href, route.visit, () => {});
            else {
              stage.arriveWith(MARK_MODEL, true);
              router.push(href);
            }
          },
          saved.text,
        ),
      );
    }
    if (info.tour.length > 0 && full?.nav) chips.push(chip("tour", "Show me around", tour.start));
    // The field of the top bar opens his bubble, so this chip is the way to the Ask page with every question.
    if (view !== "ask") chips.push(chip("questions", "All questions", () => router.push(withPersona(`/${repo}/ask`, persona))));
    return chips;
  };

  const withField = full !== null && full.scene?.field !== false && repo !== null && info?.canAsk === true;

  return (
    <div className="checky-layer">
      <div ref={figureRef} className="checky-figure">
        <button
          type="button"
          className="checky-btn"
          aria-label={name ? `Checky. Ask me about ${name}` : "Checky"}
          aria-expanded={open}
          aria-controls={open ? BUBBLE_ID : undefined}
          onClick={(event) => {
            if (drag.wasDrag()) return;
            openerRef.current = null;
            window.clearTimeout(openTimer.current);
            const show = () => api.openBubble(undefined, { focus: true });
            if (open) api.closeBubble();
            // A key (detail 0) and a finger open at once. A mouse click waits for a second one, so
            // petting him does not flash the bubble; the second click of a double click opens nothing.
            else if (event.detail === 0 || (event.nativeEvent as PointerEvent).pointerType === "touch") show();
            else if (event.detail === 1) openTimer.current = window.setTimeout(show, PET_WAIT_MS);
          }}
          // A line he just said (after a drop, on arrival) keeps the word: no "Hm?" over it.
          onPointerEnter={small ? undefined : life.onPointerEnter}
          onDoubleClick={life.onDoubleClick}
          onPointerDown={(event) => {
            // The second press of a double click: the bubble of the first click must not open under it.
            window.clearTimeout(openTimer.current);
            drag.onPointerDown(event);
          }}
        >
          <span className="checky-body">
            <span className="checky-face">
              {/* Two layers of the drawing; the stage sets their src. A plain img, as in Mascot. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img className="checky-img" alt="" draggable={false} />
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img className="checky-img" alt="" draggable={false} />
            </span>
          </span>
          {running && !open ? <span className="checky-badge">{seconds} s</span> : null}
        </button>
        {small && !open ? (
          <div key={small.count} ref={bubbleRef} className="checky-bubble checky-say">
            {small.text}
            {small.mark ? <span className="mt-0.5 block text-xs font-normal text-muted-foreground">{small.mark}</span> : null}
          </div>
        ) : null}
        {full ? (
          <CheckyBubble
            key={full.count}
            bubbleRef={bubbleRef}
            line={lineShown}
            seconds={!full.scene && ask ? seconds : null}
            error={!full.scene && !ask ? failure?.error : null}
            mark={full.scene || (!ask && !failure) ? full.mark : undefined}
            chips={full.scene ? full.scene.chips : usualChips()}
            field={
              withField
                ? {
                    value: text,
                    placeholder: full.placeholder,
                    label: `Ask Checky about ${name}`,
                    onChange: (value) => {
                      setText(value);
                      setFailure(null);
                    },
                    onSubmit: submit,
                  }
                : null
            }
            focus={full.focus}
          />
        ) : null}
      </div>
      <div className="sr-only" aria-live="polite">
        {live}
      </div>
    </div>
  );
}
