// What the companion in the browser gets from the server (GET /api/<repo>/checky). Types only.

/** A saved question whose answer is in the export, so Checky can open it at once. */
export interface CheckySavedQuestion {
  /** The question as it is listed on the Ask page. */
  text: string;
  /** Id of the answer note. */
  answerId: string;
}

/** One stop of the tour "Show me around". */
export interface CheckyTourStop {
  /** Id of the navigation item (lib/nav.ts), one of TOUR_ORDER (lib/checkyGuide.ts). */
  nav: string;
  /** The one sentence Checky says there, about the box he spotlights. A count in it comes from the export. */
  line: string;
}

export interface CheckyInfo {
  repo: string;
  displayName: string;
  /** Whether this login may ask (roles "ask" and "admin"; always true without login). */
  canAsk: boolean;
  /** Whether the start page of the repository shows a briefing for this persona. false: the overview without one. */
  briefing: boolean;
  /** The finding the briefing of this persona names first, with the address of its page. null: none. */
  fixFirst: { title: string; href: string } | null;
  /** Saved questions with an answer, at most three, in the order of the Ask page. */
  saved: CheckySavedQuestion[];
  /** A line for each stop of the tour, only views that have data, in the order of the tab bar. */
  tour: CheckyTourStop[];
}
