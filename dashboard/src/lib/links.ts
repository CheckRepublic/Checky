// Addresses of the views of build stage 1 and 2. AppLink adds the persona.

const segment = (value: string): string => encodeURIComponent(value);

function query(params: Record<string, string | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(key, value);
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

/** The page of one finding. id is the id of the finding.ranked note or of its candidate. */
export function findingHref(repo: string, id: string, anchor?: string): string {
  return `/${segment(repo)}/findings/${segment(id)}${anchor ? `#${anchor}` : ""}`;
}

/** The list of findings. page is the page of the ranked findings, from 2 on. dismissed "1" also lists dismissed findings. */
export function findingsHref(repo: string, params: { snapshot?: string; detector?: string; category?: string; module?: string; page?: string; dismissed?: string } = {}): string {
  return `/${segment(repo)}/findings${query(params)}`;
}

/** The module map. highlight marks modules, select opens the panel of one module. */
export function mapHref(repo: string, params: { snapshot?: string; highlight?: readonly string[]; select?: string; edge?: string } = {}): string {
  return `/${segment(repo)}/map${query({
    snapshot: params.snapshot,
    highlight: params.highlight && params.highlight.length > 0 ? params.highlight.join(",") : undefined,
    select: params.select,
    edge: params.edge,
  })}`;
}

/** The focus view of one module. */
export function moduleHref(repo: string, module: string, snapshot?: string): string {
  return `/${segment(repo)}/map/${segment(module)}${query({ snapshot })}`;
}

/** The overview of an org. */
export function orgHref(org: string): string {
  return `/org/${segment(org)}`;
}

/** What the list of findings of an org is filtered by and how it is laid out. view "turns" is the in-turn list. */
export interface OrgFindingsParams {
  view?: string;
  repo?: string;
  detector?: string;
  category?: string;
}

const ORG_FINDINGS_PARAMS = ["view", "repo", "detector", "category"] as const;

/** The findings of the repos of an org, filtered by repo, detector or category. */
export function orgFindingsHref(org: string, params: OrgFindingsParams = {}): string {
  return `${orgHref(org)}/findings${query({ view: params.view, repo: params.repo, detector: params.detector, category: params.category })}`;
}

/** The map of the repos of an org and the links between them. repo selects one repository. */
export function orgMapHref(org: string, params: { repo?: string } = {}): string {
  return `${orgHref(org)}/map${query(params)}`;
}

/** The search param that carries the org list a finding was opened from. */
export const FROM_PARAM = "from";

/** The value of the from param: the org and the query of its list, as "<org>?<query>". */
export function orgFindingsFrom(org: string, params: OrgFindingsParams = {}): string {
  return `${org}${query({ view: params.view, repo: params.repo, detector: params.detector, category: params.category })}`;
}

/** The page of one finding, opened from the list of findings of an org: its breadcrumb leads back to that list. */
export function findingFromOrgHref(repo: string, id: string, org: string, params: OrgFindingsParams = {}): string {
  return `${findingHref(repo, id)}${query({ [FROM_PARAM]: orgFindingsFrom(org, params) })}`;
}

// The from param comes from the address bar, so anyone can write anything into it. It only ever turns back
// into orgFindingsHref of an org the caller knows, with the four params of that list, so it cannot lead
// anywhere else. The length limits keep a crafted value out of the breadcrumb.
const ORG_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/;
const MAX_VALUE = 200;

/**
 * The org list a finding page was opened from, or null when the value is missing, malformed or names an
 * org that is not in `known`. Unknown params are dropped, and view keeps only the one value it has.
 */
export function parseOrgFindingsFrom(value: string | null | undefined, known: readonly string[]): { org: string; params: OrgFindingsParams } | null {
  if (!value || value.length > 1000) return null;
  const at = value.indexOf("?");
  const org = at < 0 ? value : value.slice(0, at);
  if (!ORG_NAME.test(org) || org.includes("..") || !known.includes(org)) return null;
  const search = new URLSearchParams(at < 0 ? "" : value.slice(at + 1));
  const params: OrgFindingsParams = {};
  for (const name of ORG_FINDINGS_PARAMS) {
    const entry = search.get(name);
    if (entry && entry.length <= MAX_VALUE && !/[\u0000-\u001f]/.test(entry)) params[name] = entry;
  }
  if (params.view !== "turns") delete params.view;
  return { org, params };
}
