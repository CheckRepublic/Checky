// The seam between the companion and its parts (life, drag, tour). The companion implements CheckyApi;
// the parts only call it. Types only.

import type { CheckyView } from "@/lib/checkyGuide";
import type { LineMoment } from "@/lib/checkyLines";
import type { CheckyInfo } from "@/lib/checkyTypes";
import type { MascotMood } from "@/lib/mascot";

export interface SayOptions {
  /** How Checky knows it: MARK_BOARD or MARK_MODEL. Character lines carry none. */
  mark?: string;
  /** Milliseconds until the small bubble hides. Default 3500. 0: it stays until the next line. */
  ms?: number;
}

export interface BubbleChip {
  id: string;
  label: string;
  /** Full text when the label is cut. */
  title?: string;
  run: () => void;
}

/** What the full bubble shows instead of its usual content, for example a stop of the tour. */
export interface BubbleScene {
  text: string;
  mark?: string;
  chips: BubbleChip[];
  /** false hides the question field for this scene. */
  field?: boolean;
}

/**
 * Where Checky can stand: an element, his home on this page, the dock, or a free point
 * (top left corner of Checky in window coordinates).
 */
export type CheckySpot = HTMLElement | "home" | "dock" | { x: number; y: number };

export interface SpotOptions {
  /** Stand inside the top right corner of the element instead of filling it like a perch. */
  corner?: boolean;
}

/** The page Checky is on. A new object on every route change, so effects can depend on `visit`. */
export interface CheckyPage {
  pathname: string;
  repo: string | null;
  view: CheckyView;
  /** Counts up on every route change. */
  visit: number;
  /** The first page of this browser session: the greeting has the word, and there is no walk. */
  first: boolean;
  /** Checky pressed the control that led here (a lead or the tour), so he speaks for himself on arrival. */
  led: boolean;
}

export interface CheckyApi {
  /** Checky's own element (the button), or null before the first paint. */
  element(): HTMLElement | null;
  page(): CheckyPage;
  /** The answer of GET /api/<repo>/checky for this page, or null (start page, not loaded yet). */
  info(): CheckyInfo | null;
  /** The mood of his home on this page (data-checky-mood), or null without a place. */
  placeMood(): MascotMood | null;
  /** He walks, presses or is held. */
  busy(): boolean;
  /** A question is running. */
  asking(): boolean;
  bubbleOpen(): boolean;
  /** No motion: phone width or prefers-reduced-motion. */
  still(): boolean;

  /** Says a line in the small bubble. Does nothing for an empty text. */
  say(text: string, options?: SayOptions): void;
  /** Says the character line of a moment, never the same twice in a row. Returns what he said. */
  sayMoment(moment: LineMoment, options?: SayOptions): string;
  /** Opens the full bubble, with a scene or with its usual content. `focus` moves the focus into it. */
  openBubble(scene?: BubbleScene, options?: { focus?: boolean }): void;
  closeBubble(): void;

  /**
   * Shows a drawing. null: back to the mood of his place. `once`: the drawing plays one cycle
   * (2.4 s) and then he is back in the mood of his place.
   */
  setMood(mood: MascotMood | null, options?: { once?: boolean }): void;
  /** Walks to a spot and stands there. Resolves on arrival. */
  walkTo(spot: CheckySpot, options?: SpotOptions): Promise<void>;
  /** Walks to a control, hops on it, the control flashes, then its real click() is called. */
  press(control: HTMLElement): Promise<void>;
  /** Resolves when he stands: no walk and no press is running. After a route change: when he arrived. */
  settled(): Promise<void>;
  /** While dragged: puts him at a point (top left corner, window coordinates). null lets go. */
  hold(point: { x: number; y: number } | null): void;
  /** Puts him at a spot without a walk. He stays there until the next page. */
  park(spot: CheckySpot, options?: SpotOptions): void;
  /** A short motion of his body. null stops "wiggle". No effect when still() is true. */
  effect(name: "wiggle" | "squash" | "hop" | null): void;
}
