import "server-only";

import { getNotes } from "./board";
import { parseInsights, type Insights } from "./insightsFacts";
import type { Facts } from "./today";

/**
 * The chart data of one comparison: the insights.facts note in the frame of its news.facts note. null when the
 * export holds none, as before the thinker ran: the page then draws no chart that needs it.
 */
export async function getInsights(repo: string, facts: Facts): Promise<Insights | null> {
  const notes = await getNotes(repo, "insights.facts");
  const note = notes.find((entry) => entry.frame === facts.note.frame && entry.status !== "rejected" && entry.status !== "superseded");
  return note ? parseInsights(note.payload) : null;
}
