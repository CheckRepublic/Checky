// Where Checky is and where he can take someone: pure functions for the companion (docs/adr/0261, 0262).
// No server code and no DOM here, so the tests run them in Node.

/** A page of the dashboard as the companion tells them apart. */
export type CheckyView =
  | "start"
  | "briefing"
  | "findings"
  | "finding"
  | "drift"
  | "map"
  | "module"
  | "adrs"
  | "ask"
  | "topics"
  | "bonus"
  | "runs"
  | "note"
  | "other";

/** Segments below "/<repo>" that name a view. */
const SEGMENT_VIEW: Record<string, CheckyView> = {
  findings: "findings",
  drift: "drift",
  map: "map",
  adrs: "adrs",
  ask: "ask",
  topics: "topics",
  bonus: "bonus",
  runs: "runs",
  notes: "note",
};

/** First path segments that are no repository. */
const NOT_A_REPO = new Set(["checky", "login", "logout", "api", "_next"]);

/** The repository and the view of a pathname. "/" is the start page; "/checky" and unknown paths are "other". */
export function viewOf(pathname: string): { repo: string | null; view: CheckyView } {
  const parts = pathname.split("/").filter(Boolean).map((part) => decodeURIComponent(part));
  const [first, second, third] = parts;
  if (!first) return { repo: null, view: "start" };
  if (NOT_A_REPO.has(first)) return { repo: null, view: "other" };
  if (!second) return { repo: first, view: "briefing" };
  const view = SEGMENT_VIEW[second];
  if (!view) return { repo: first, view: "other" };
  if (view === "findings" && third) return { repo: first, view: "finding" };
  if (view === "map" && third) return { repo: first, view: "module" };
  if (view === "note" && !third) return { repo: first, view: "other" };
  return { repo: first, view };
}

/** The one fixed line Checky says about a page when his bubble opens there. */
export const PAGE_LINES: Record<CheckyView, string> = {
  start: "Every repository I read. Pick one and I take you in.",
  briefing: "Today's briefing: what to fix first, and why.",
  findings: "Every finding, ranked. The top one is the one to fix first.",
  finding: "One finding, from the statement down to the lines of code.",
  drift: "What changed in the structure between two snapshots.",
  map: "The modules and how they depend on each other.",
  module: "One module: its neighbours, its files and its findings.",
  adrs: "The decisions, and where the code breaks them.",
  ask: "Your questions and my answers. Every answer is built from notes on the board.",
  topics: "Findings that belong together, grouped by topic.",
  bonus: "Before and after March 2025: AI markers, and how pull requests were reviewed.",
  runs: "Every run: which model it asked and what it cost.",
  note: "One note, and every note it was derived from.",
  other: "",
};

/** Other words people type for a view. The label and the id of a navigation item always match too. */
const VIEW_WORDS: Record<string, readonly string[]> = {
  briefing: ["briefing", "home", "overview", "start", "today"],
  findings: ["findings", "finding", "issues", "problems"],
  drift: ["drift", "changes", "diff"],
  map: ["map", "modules", "module map", "graph", "architecture"],
  adrs: ["decisions", "decision", "adrs", "adr", "rules"],
  ask: ["ask", "questions", "answers"],
  topics: ["topics", "topic"],
  bonus: ["bonus", "before after", "before/after", "cohorts", "ai", "review", "reviews"],
  runs: ["runs", "cost", "costs", "runs and cost", "usage"],
};

/** Words in front of a view name that mean "take me there". */
const GO_PREFIX = /^(?:please\s+)?(?:(?:go|take me|bring me|jump|navigate|switch|show me|show|open)\s+)?(?:to\s+)?(?:the\s+)?/;

function normal(text: string): string {
  return text.toLowerCase().replace(/[?!.,;:]+$/g, "").replace(/\s+/g, " ").trim();
}

/**
 * The navigation item a typed text names, or null when the text is a question. Only a text that is a
 * view name (with an optional "go to", "show me the" in front, and "page" or "view" behind) matches:
 * "drift", "show me the map", "open decisions". "why did the drift grow?" is a question.
 */
export function matchView<Link extends { id: string; label: string }>(text: string, links: readonly Link[]): Link | null {
  const cleaned = normal(text).replace(GO_PREFIX, "").replace(/\s+(?:page|view|tab)$/, "");
  if (!cleaned || cleaned.split(" ").length > 3) return null;
  for (const link of links) {
    const names = new Set<string>([link.id, normal(link.label), ...(VIEW_WORDS[link.id] ?? [])]);
    if (names.has(cleaned)) return link;
  }
  return null;
}

/** The navigation items of the tour, in its order. Only the ones the repository has data for are stops. */
export const TOUR_ORDER = ["map", "findings", "drift", "adrs"] as const;

export interface SnapPoint<T> {
  x: number;
  y: number;
  item: T;
}

/** The nearest of `points` to (x, y) within `within` pixels, or null. For the drop after a drag. */
export function nearestSnap<T>(x: number, y: number, points: readonly SnapPoint<T>[], within: number): SnapPoint<T> | null {
  let best: SnapPoint<T> | null = null;
  let bestDistance = within;
  for (const point of points) {
    const distance = Math.hypot(point.x - x, point.y - y);
    if (distance <= bestDistance) {
      best = point;
      bestDistance = distance;
    }
  }
  return best;
}
