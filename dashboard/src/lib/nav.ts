// The one place that defines the navigation of a repo.
// A link is shown only when the export holds data for its view.

export interface NavItem {
  id: string;
  label: string;
  icon: NavIconId;
  /** Path below "/<repo>". The empty string is the repo start page. */
  path: string;
  /** Kinds of which at least one must exist. null: the link is always shown. */
  requires: readonly string[] | null;
  /** Label used while the required kinds are missing. Without it the link is hidden. */
  labelWithoutData?: string;
  /** Drawn as the search field in the first header row instead of a chip in the second. */
  search?: true;
}

/**
 * Serializable icon id. The component behind it lives in MainNav (a client
 * component), so this file stays importable from server and client code alike.
 */
export type NavIconId = "briefing" | "findings" | "drift" | "map" | "adrs" | "ask" | "topics" | "bonus" | "runs" | "overview";

export const NAV: readonly NavItem[] = [
  { id: "briefing", icon: "briefing", label: "Briefing", path: "", requires: ["briefing"], labelWithoutData: "Overview" },
  { id: "findings", icon: "findings", label: "Findings", path: "/findings", requires: ["finding.ranked"] },
  { id: "drift", icon: "drift", label: "Drift", path: "/drift", requires: ["drift.item"] },
  { id: "map", icon: "map", label: "Map", path: "/map", requires: ["code.dependency_graph"] },
  { id: "adrs", icon: "adrs", label: "Decisions", path: "/adrs", requires: ["adr"] },
  { id: "ask", icon: "ask", label: "Ask", path: "/ask", requires: ["answer", "finding.ranked"], search: true },
  { id: "topics", icon: "topics", label: "Topics", path: "/topics", requires: ["topic"] },
  { id: "bonus", icon: "bonus", label: "Before/after March 2025", path: "/bonus", requires: ["cohort.report"] },
  { id: "runs", icon: "runs", label: "Runs and cost", path: "/runs", requires: null },
];

export interface NavLink {
  id: string;
  label: string;
  icon: NavIconId;
  href: string;
  search: boolean;
}

/** Links for one repo, filtered by the kinds in its manifest. */
export function navFor(repo: string, kinds: Record<string, number>): NavLink[] {
  const links: NavLink[] = [];
  for (const item of NAV) {
    const href = `/${repo}${item.path}`;
    const base = { id: item.id, icon: item.icon, href, search: item.search === true };
    if (item.requires === null || item.requires.some((kind) => (kinds[kind] ?? 0) > 0)) {
      links.push({ ...base, label: item.label });
    } else if (item.labelWithoutData) {
      links.push({ ...base, label: item.labelWithoutData });
    }
  }
  return links;
}

/** The views of an org, below "/org/<org>". */
export const ORG_NAV: readonly { id: string; label: string; icon: NavIconId; path: string }[] = [
  { id: "overview", icon: "overview", label: "Overview", path: "" },
  { id: "findings", icon: "findings", label: "Findings", path: "/findings" },
  { id: "map", icon: "map", label: "Repository map", path: "/map" },
];

/**
 * Links for one org. All three are always shown: the overview lists every member, and the findings
 * and the map say on their page when the rollup has nothing for them.
 */
export function orgNavFor(org: string): NavLink[] {
  const root = `/org/${encodeURIComponent(org)}`;
  return ORG_NAV.map((item) => ({ id: item.id, icon: item.icon, label: item.label, href: `${root}${item.path}`, search: false }));
}

/**
 * Whether a nav link is the current page. The repo start page matches only
 * itself; every other link also matches the pages below it.
 */
export function isNavActive(pathname: string, root: string, href: string): boolean {
  return href === root ? pathname === root : pathname === href || pathname.startsWith(`${href}/`);
}
