/**
 * Launches in agentic coding after the March 2025 cutoff, drawn on the period strip of the page "Before/after".
 * They are industry dates, not facts of the repository, which may never have used any of these tools.
 * Each date is the day of the vendor's own announcement.
 */
export interface Milestone {
  /** ISO day of the announcement. */
  date: string;
  /** The name in the legend and the hover card. */
  label: string;
  /** What shipped, in one line for the hover card. */
  detail: string;
}

export const AGENTIC_MILESTONES: readonly Milestone[] = [
  { date: "2025-04-16", label: "Codex CLI", detail: "OpenAI's open-source coding agent for the terminal" },
  { date: "2025-05-16", label: "Codex", detail: "OpenAI's cloud agent, each task in its own sandbox" },
  { date: "2025-05-19", label: "Copilot coding agent", detail: "Assign an issue to Copilot, get a pull request back" },
  { date: "2025-05-22", label: "Claude Code GA", detail: "Out of research preview, together with Claude 4" },
  { date: "2025-06-25", label: "Gemini CLI", detail: "Google's open-source agent for the terminal" },
  { date: "2025-09-29", label: "Claude Agent SDK", detail: "The agent loop behind Claude Code as an SDK, with Claude Sonnet 4.5" },
  { date: "2025-10-29", label: "Cursor 2.0", detail: "Up to eight agents at once, each in its own worktree" },
  { date: "2025-11-18", label: "Antigravity", detail: "Google's agent-first IDE, with Gemini 3" },
  { date: "2026-02-05", label: "GPT-5.3-Codex", detail: "New coding model in the Codex app, CLI and IDE extensions" },
  { date: "2026-04-02", label: "Cursor 3", detail: "A separate window for running agents, next to the editor" },
];

export interface MilestoneMark {
  /** Place on the strip, 0 at the start of the history and 1 at its end. */
  at: number;
  /** One launch, or several close enough to share a marker. */
  items: Milestone[];
}

/**
 * The launches after the cutoff and inside the history, placed on the strip. Launches less than `gap` of the strip
 * apart share a marker: May 2025 has three in one week, and on a narrow screen their markers would overlap.
 */
export function milestoneMarks(input: { windowFrom: string; cutoff: string; windowTo: string }, gap = 0.028, milestones: readonly Milestone[] = AGENTIC_MILESTONES): MilestoneMark[] {
  const start = Date.parse(input.windowFrom);
  const end = Date.parse(input.windowTo);
  const cutoff = Date.parse(input.cutoff);
  if ([start, end, cutoff].some(Number.isNaN) || !(end > start)) return [];
  const marks: MilestoneMark[] = [];
  for (const milestone of [...milestones].sort((a, b) => a.date.localeCompare(b.date))) {
    const time = Date.parse(milestone.date);
    if (!(time > cutoff) || time < start || time > end) continue;
    const at = (time - start) / (end - start);
    const last = marks.at(-1);
    if (last && at - last.at < gap) last.items.push(milestone);
    else marks.push({ at, items: [milestone] });
  }
  return marks;
}
