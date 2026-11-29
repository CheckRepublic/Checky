// What the companion in the browser gets from the server (GET /api/<repo>/checky and
// GET /api/<repo>/questions). Types only.

/** A saved question whose answer is in the export, so Checky can open it at once. */
export interface CheckySavedQuestion {
  /** The question as it is listed in the history of his desk. */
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
  /** Saved questions with an answer, at most three, newest first. */
  saved: CheckySavedQuestion[];
  /** A line for each stop of the tour, only views that have data, in the order of the tab bar. */
  tour: CheckyTourStop[];
}

/** One question in the history of Checky's desk (docs/adr/0320). */
export interface QuestionEntry {
  /** Id of the question note. */
  id: string;
  /** The typed question, or the question the persona asks without typing it. */
  text: string;
  /** The persona it was asked as, as a label. */
  persona: string;
  /** No typed text: the persona's own question. */
  implicit: boolean;
  /** Answered again on every run, and shown to every login. */
  saved: boolean;
  /** Saved in the repo file, so it has no time of its own. */
  fromRepoFile: boolean;
  /** When it was asked (ISO), for the order. */
  askedAt: string;
  /** The same, for the list ("2026-11-28 10:12 UTC"); empty for a question from the repo file. */
  when: string;
  /** Id of its current answer note. null: no answer, or the last try failed. */
  answerId: string | null;
  /** The title of that answer. */
  title: string;
  /** The last try to answer it failed. */
  failed: boolean;
}

/** The history of his desk: the saved questions and the viewer's own, each newest first. */
export type QuestionList = { ok: true; saved: QuestionEntry[]; asked: QuestionEntry[] } | { ok: false; error: string };
