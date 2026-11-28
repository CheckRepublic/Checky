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
