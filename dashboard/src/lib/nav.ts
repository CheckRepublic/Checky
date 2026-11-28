// The one place that defines the navigation of a repo.
// A link is shown only when the export holds data for its view.

export interface NavItem {
  id: string;
  label: string;
  /** Path below "/<repo>". The empty string is the repo start page. */
  path: string;
  /** Kinds of which at least one must exist. null: the link is always shown. */
  requires: readonly string[] | null;
  /** Label used while the required kinds are missing. Without it the link is hidden. */
  labelWithoutData?: string;
}

export const NAV: readonly NavItem[] = [
  { id: "briefing", label: "Briefing", path: "", requires: ["briefing"], labelWithoutData: "Overview" },
  { id: "map", label: "Map", path: "/map", requires: ["code.dependency_graph"] },
  { id: "findings", label: "Findings", path: "/findings", requires: ["finding.ranked"] },
  { id: "drift", label: "Drift", path: "/drift", requires: ["drift.item"] },
  { id: "adrs", label: "Decisions", path: "/adrs", requires: ["adr"] },
  { id: "ask", label: "Ask", path: "/ask", requires: ["answer", "finding.ranked"] },
  { id: "bonus", label: "Before/after March 2025", path: "/bonus", requires: ["cohort.report"] },
  { id: "topics", label: "Topics", path: "/topics", requires: ["topic"] },
  { id: "runs", label: "Runs and cost", path: "/runs", requires: null },
];

export interface NavLink {
  id: string;
  label: string;
  href: string;
  /** Number of notes of the kind behind the link. null when the link stands for no single kind. */
  count: number | null;
}

/** Links for one repo, filtered by the kinds in its manifest. */
export function navFor(repo: string, kinds: Record<string, number>): NavLink[] {
  const links: NavLink[] = [];
  for (const item of NAV) {
    const href = `/${repo}${item.path}`;
    if (item.requires === null) {
      links.push({ id: item.id, label: item.label, href, count: null });
      continue;
    }
    const count = item.requires.reduce((sum, kind) => sum + (kinds[kind] ?? 0), 0);
    if (count > 0) {
      links.push({ id: item.id, label: item.label, href, count: item.requires.length === 1 ? count : null });
    } else if (item.labelWithoutData) {
      links.push({ id: item.id, label: item.labelWithoutData, href, count: null });
    }
  }
  return links;
}
