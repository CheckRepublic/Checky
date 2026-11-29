"use client";

import { SearchIcon } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { atLeastConfident, RANGE_EVENT } from "@/lib/decisionStrip";

type Sort = "oldest" | "newest" | "title";

/** How many decisions the list shows before "Show more". A repository with hundreds of drafts would make the page tens of screens long. */
const PAGE = 20;

const SORTS: Array<{ value: Sort; label: string }> = [
  { value: "oldest", label: "Oldest first" },
  { value: "newest", label: "Newest first" },
  { value: "title", label: "Title, A to Z" },
];

interface DecisionListControlsProps {
  /** Id of the element that holds the lists. Every entry in it carries data-decision, data-date, data-title, data-search and data-confidence. */
  scope: string;
  /**
   * Changes when the entries change, for example their ids joined. A verdict replaces an entry by a new one
   * while the page is open, and the new one has no place in the order and no filter until this runs again.
   */
  entries: string;
  /** The confidence values of the entries, lowest first. With fewer than two there is nothing to filter. */
  levels?: number[];
  /** The lists themselves. They sit between the controls and the "Show more" button. */
  children?: ReactNode;
}

/**
 * Search and sort order for the decisions below. The entries are rendered on the server and stay where
 * they are: this only hides the ones that do not match and gives the others their place in the order.
 * When the time strip is zoomed, the list shows the decisions of the span the strip shows.
 * The list shows the first PAGE matches of the order; the button below it shows the next ones.
 */
export function DecisionListControls({ scope, entries, levels = [], children }: DecisionListControlsProps) {
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<Sort>("oldest");
  const [least, setLeast] = useState(0);
  const [range, setRange] = useState<{ from: string; to: string } | null>(null);
  const [limit, setLimit] = useState(PAGE);
  const more = useRef<HTMLDivElement>(null);
  const rest = useRef<HTMLSpanElement>(null);
  const count = useRef<HTMLSpanElement>(null);
  const empty = useRef<HTMLParagraphElement>(null);

  // A mark of the history chart links to its decision (#adr-id): the list runs again, so a row beyond the first page shows.
  const [hash, setHash] = useState("");
  useEffect(() => {
    const onHash = () => setHash(window.location.hash);
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    const onRange = (event: Event) => {
      setRange((event as CustomEvent<{ from: string; to: string } | null>).detail);
      setLimit(PAGE);
    };
    window.addEventListener(RANGE_EVENT, onRange);
    return () => window.removeEventListener(RANGE_EVENT, onRange);
  }, []);

  useEffect(() => {
    const root = document.getElementById(scope);
    if (!root) return;
    const items = [...root.querySelectorAll<HTMLElement>("[data-decision]")];
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    const filtered = words.length > 0 || range !== null || least > 0;
    // A shorter list makes the page shorter, and a browser then moves what the reader looks at: the
    // strip would jump while it is zoomed. So the list keeps the room it had while a filter is on.
    if (!filtered) root.style.minHeight = "";
    else if (!root.style.minHeight) root.style.minHeight = `${root.offsetHeight}px`;

    const byDate = (a: HTMLElement, b: HTMLElement) => (a.dataset.date ?? "").localeCompare(b.dataset.date ?? "") || (a.dataset.title ?? "").localeCompare(b.dataset.title ?? "");
    const ordered = [...items].sort(sort === "title" ? (a, b) => (a.dataset.title ?? "").localeCompare(b.dataset.title ?? "") : byDate);
    if (sort === "newest") ordered.reverse();
    ordered.forEach((item, index) => {
      item.style.order = String(index);
    });

    // A link to one decision (#id) must find its row, also beyond the first page.
    const linked = window.location.hash.slice(1);
    let shown = 0;
    for (const item of ordered) {
      const text = item.dataset.search ?? "";
      const date = item.dataset.date ?? "";
      const confidence = item.dataset.confidence ? Number(item.dataset.confidence) : null;
      const visible =
        words.every((word) => text.includes(word)) && (range === null || (date >= range.from && date <= range.to)) && atLeastConfident(confidence, least);
      if (visible) shown += 1;
      item.hidden = !visible || (shown > limit && !(linked !== "" && (item.id === linked || item.querySelector(`[id="${CSS.escape(linked)}"]`) !== null)));
    }
    if (more.current) more.current.hidden = shown <= limit;
    if (rest.current) rest.current.textContent = `${Math.min(limit, shown)} of ${shown} shown`;
    // A folded group opens while a filter is on, so a match inside it is seen, and goes away when it holds none.
    for (const fold of root.querySelectorAll<HTMLDetailsElement>("details[data-fold]")) {
      const inside = [...fold.querySelectorAll<HTMLElement>("[data-decision]")];
      if (inside.length === 0) continue;
      const matches = inside.some((item) => !item.hidden);
      fold.hidden = filtered && !matches;
      if (filtered && matches) fold.open = true;
    }
    if (count.current) count.current.textContent = filtered ? `${shown} of ${items.length} decisions` : `${items.length} decisions`;
    if (empty.current) empty.current.hidden = shown > 0;
  }, [query, sort, least, range, limit, hash, scope, entries]);

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2 text-[13px]">
        <label className="relative flex min-w-0 flex-1 basis-64 items-center">
          <span className="sr-only">Search the decisions</span>
          <SearchIcon className="pointer-events-none absolute left-3 size-3.5 text-muted-foreground" aria-hidden="true" />
          <Input
            type="search"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setLimit(PAGE);
            }}
            placeholder="Search title, decision, reason or a pull request number"
            className="h-8 pl-8"
          />
        </label>
        <label className="flex items-center gap-2 text-xs text-muted-foreground">
          Sort
          <select
            value={sort}
            onChange={(event) => {
              setSort(event.target.value as Sort);
              setLimit(PAGE);
            }}
            className="h-8 rounded-lg border border-input bg-card pr-2.5 pl-3 text-sm text-foreground transition-colors outline-none hover:bg-surface-hover focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-ring/25"
          >
            {SORTS.map((entry) => (
              <option key={entry.value} value={entry.value}>
                {entry.label}
              </option>
            ))}
          </select>
        </label>
        {levels.length > 1 ? (
          <label className="flex items-center gap-2 text-xs text-muted-foreground" title="How much a draft rests on: a stated reason, two changes or more, a measured difference. Documented and confirmed decisions always stay.">
            Confidence
            <select
              value={least}
              onChange={(event) => {
                setLeast(Number(event.target.value));
                setLimit(PAGE);
              }}
              className="h-8 rounded-lg border border-input bg-card pr-2.5 pl-3 text-sm text-foreground transition-colors outline-none hover:bg-surface-hover focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-ring/25"
            >
              <option value={0}>Any</option>
              {levels.slice(1).map((level) => (
                <option key={level} value={level}>
                  At least {Math.round(level * 100)}%
                </option>
              ))}
            </select>
          </label>
        ) : null}
        <span className="text-xs text-muted-foreground tabular-nums">
          <span ref={count} />
          {range ? <span> in the selected period</span> : null}
        </span>
      </div>
      <p ref={empty} hidden className="m-0 text-sm text-muted-foreground">
        No decision matches. Clear the search and the confidence filter, or show the whole history.
      </p>
      {children}
      <div ref={more} hidden className="flex flex-wrap items-center gap-3 border-t border-border pt-3">
        <Button type="button" variant="secondary" size="sm" onClick={() => setLimit((current) => current + PAGE)}>
          Show {PAGE} more
        </Button>
        <Button type="button" variant="link" size="sm" onClick={() => setLimit(Number.MAX_SAFE_INTEGER)}>
          Show all
        </Button>
        <span ref={rest} className="text-xs text-muted-foreground tabular-nums" />
      </div>
    </div>
  );
}
