"use client";

import { useEffect, useRef } from "react";

const COUNT_MS = 700;
const PULSE_MS = 1600;
const INT = new Intl.NumberFormat("en-US");

const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** True while the card around the number still fades in. A number the reader has already read must not jump back to 0. */
function fadingIn(element: HTMLElement): boolean {
  return (element.closest(".briefing-in")?.getAnimations() ?? []).some((animation) => animation.playState === "running" || animation.pending);
}

interface BriefingMotionProps {
  /** When the export was written. LiveReload loads the page data again after it changed. */
  stamp: string;
  /** Role and comparison. Tiles are only compared with the same view of an earlier export. */
  view: string;
}

/**
 * The motion of the briefing that CSS alone cannot do. Renders nothing and reads the page through two attributes.
 * - `data-briefing-count`: the key figure counts up to its value once, on load.
 * - `data-briefing-sig`: after a new export, a tile whose mark changed, or that is new, gets one pulse
 *   (`data-briefing-pulse`, drawn in globals.css).
 * Both stay off under prefers-reduced-motion.
 */
export function BriefingMotion({ stamp, view }: BriefingMotionProps) {
  const seen = useRef<{ stamp: string; views: Map<string, Map<string, string>> } | null>(null);

  useEffect(() => {
    if (reducedMotion()) return;
    const targets = [...document.querySelectorAll<HTMLElement>("[data-briefing-count]")].flatMap((element) => {
      const value = Number(element.dataset.briefingCount);
      const node = element.firstChild;
      return node && Number.isInteger(value) && value > 1 && fadingIn(element) ? [{ node, value, text: node.nodeValue }] : [];
    });
    const started = performance.now();
    let frame = requestAnimationFrame(function step(now) {
      const progress = Math.min(1, (now - started) / COUNT_MS);
      const eased = 1 - (1 - progress) ** 3;
      // The last frame writes the text of the server again, so the number ends exactly as it was sent.
      for (const target of targets) target.node.nodeValue = progress === 1 ? target.text : INT.format(Math.round(target.value * eased));
      if (progress < 1) frame = requestAnimationFrame(step);
    });
    return () => {
      cancelAnimationFrame(frame);
      for (const target of targets) target.node.nodeValue = target.text;
    };
  }, []);

  useEffect(() => {
    const tiles = [...document.querySelectorAll<HTMLElement>("[data-briefing-sig]")];
    const marks = new Map(tiles.map((tile) => [tile.dataset.checkyTarget ?? "", tile.dataset.briefingSig ?? ""]));
    const before = seen.current;
    const earlier = before?.views.get(view);
    const changed = before && earlier && before.stamp !== stamp && !reducedMotion() ? tiles.filter((tile) => earlier.get(tile.dataset.checkyTarget ?? "") !== tile.dataset.briefingSig) : [];
    const stop = () => changed.forEach((tile) => tile.removeAttribute("data-briefing-pulse"));
    changed.forEach((tile) => tile.setAttribute("data-briefing-pulse", ""));
    const timer = window.setTimeout(stop, PULSE_MS);
    seen.current = { stamp, views: new Map(before?.views).set(view, marks) };
    return () => {
      window.clearTimeout(timer);
      stop();
    };
  }, [stamp, view]);

  return null;
}
