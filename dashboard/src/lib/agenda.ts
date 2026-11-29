// The agenda for the team meeting on the Decisions page (docs/adr/0329): the decisions found in the code inside the
// period, and the drift that runs against an earlier decision. The team says whether each one was intended.

import type { Decision } from "./decisions";

/** The most points of one kind on the agenda. The rest stays one click away, in the list below. */
export const AGENDA_NEW = 5;
export const AGENDA_AGAINST = 3;

export interface AgendaPoint {
  id: string;
  /** "new": a decision found in the code. "against": drift that runs against an earlier decision. */
  type: "new" | "against";
  title: string;
  /** What was decided, or what the drift is, in one or two sentences. */
  what: string;
  /** The reason a change states. Empty when none is stated. */
  reason: string;
  /** The quiet line: kind and date. */
  meta: string;
  href: string;
}

/** The first sentences of a text, at most `max` characters, cut at a sentence end where one exists. */
export function lead(text: string, max = 220): string {
  const flat = text.replace(/\s+/g, " ").replace(/`/g, "").trim();
  if (flat.length <= max) return flat;
  const cut = flat.slice(0, max);
  const end = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf("; "));
  return end > max / 3 ? `${cut.slice(0, end)}.` : `${cut.slice(0, cut.lastIndexOf(" "))} …`;
}

/** A draft opens with "The changes suggest that the team decided to …". On the agenda the point starts with the verb. */
export function said(text: string): string {
  const short = text.replace(/^The changes suggest that the team decided to\s+/i, "");
  return short === text ? text : short.charAt(0).toUpperCase() + short.slice(1);
}

/**
 * The drafts dated inside the period, the one that rests on the most first, then the newest. A draft that restates
 * another decision is no point of its own. `from` is the start of the period; without it every draft counts.
 */
export function newDecisions(decisions: readonly Decision[], from: string | null): Decision[] {
  const start = (from ?? "").slice(0, 10);
  return decisions
    .filter((decision) => decision.origin === "derived" && decision.restates === null && decision.review === null && decision.date !== "" && decision.date.slice(0, 10) >= start)
    .sort((a, b) => (b.confidence ?? 0) - (a.confidence ?? 0) || b.date.localeCompare(a.date) || a.title.localeCompare(b.title));
}

/** The agenda as plain text, for a message or a meeting note. `origin` is the address of the site. */
export function agendaText(heading: string, points: readonly AgendaPoint[], origin: string): string {
  const lines = points.map((point, index) => {
    const reason = point.reason ? ` Reason: ${point.reason}` : "";
    return `${index + 1}. ${point.title}\n   ${point.what}${reason}\n   ${origin}${point.href}`;
  });
  return [heading, "", ...lines].join("\n");
}
