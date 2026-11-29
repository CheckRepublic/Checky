"use client";

import { useEffect, useEffectEvent, useLayoutEffect, useRef, useState, type ReactNode } from "react";

import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { cn } from "@/lib/utils";

export interface HashTab {
  /** Name of the tab, also its hash: `#findings` opens the tab "findings". */
  value: string;
  label: ReactNode;
  /** Small quiet number next to the label. */
  count?: ReactNode;
  content: ReactNode;
  /**
   * Mount the content only when the tab is first shown, for canvases that need a sized container.
   * Its text is then missing from the server HTML, and anchors inside it are not found; list them in `ids`.
   */
  lazy?: boolean;
  /** More hashes that open this tab, for anchors inside a lazy tab. */
  ids?: readonly string[];
}

interface HashTabsProps {
  tabs: readonly HashTab[];
  /** The tab shown first, before the hash is read. The server page computes it from search params. */
  defaultValue?: string;
  className?: string;
  listClassName?: string;
  /** Lets the tab track wrap onto more rows on a phone instead of scrolling. */
  wrap?: boolean;
  /** Accessible name of the tab list. */
  label?: string;
}

/**
 * In-page tabs that follow the URL hash. A hash naming a tab, or naming an element inside a tab,
 * opens that tab and scrolls to the element; choosing a tab writes the hash without navigating.
 * Inactive panels stay in the DOM (hidden), so their text is in the server HTML and anchors resolve.
 */
export function HashTabs({ tabs, defaultValue, className, listClassName, wrap = false, label }: HashTabsProps) {
  const initial = defaultValue ?? tabs[0]?.value ?? "";
  const [value, setValue] = useState(initial);
  const [opened, setOpened] = useState<ReadonlySet<string>>(() => new Set([initial]));
  const [scrollTo, setScrollTo] = useState<{ id: string } | null>(null);
  const root = useRef<HTMLDivElement>(null);

  // A client navigation that changes the search params can bring a new default; follow it.
  const [lastInitial, setLastInitial] = useState(initial);
  if (lastInitial !== initial) {
    setLastInitial(initial);
    setValue(initial);
    setOpened((current) => (current.has(initial) ? current : new Set(current).add(initial)));
  }

  const show = (next: string) => {
    setValue(next);
    setOpened((current) => (current.has(next) ? current : new Set(current).add(next)));
  };

  const followHash = useEffectEvent(() => {
    const hash = decodeURIComponent(window.location.hash.slice(1));
    if (!hash || !root.current) return;
    const named = tabs.find((tab) => tab.value === hash || tab.ids?.includes(hash));
    const target = document.getElementById(hash);
    let owner = named?.value;
    if (!owner && target) {
      // Only direct panels of this tab set count, so nested HashTabs each resolve their own level.
      for (const panel of root.current.querySelectorAll<HTMLElement>(":scope > [data-hash-tab]")) {
        if (panel.contains(target)) owner = panel.dataset.hashTab;
      }
    }
    if (!owner) return;
    show(owner);
    // The browser could not scroll to an element inside a hidden panel, so scroll once it is visible.
    setScrollTo({ id: target ? hash : "" });
  });

  // A layout effect, so a hash pointing at another tab switches before the first paint after hydration.
  useLayoutEffect(() => {
    followHash();
    const onHashChange = () => followHash();
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  useEffect(() => {
    if (!scrollTo) return;
    const element = scrollTo.id ? document.getElementById(scrollTo.id) : root.current;
    element?.scrollIntoView({ block: "start" });
  }, [scrollTo]);

  return (
    <Tabs
      ref={root}
      value={value}
      onValueChange={(next) => {
        show(next);
        const url = `${window.location.pathname}${window.location.search}${next === initial ? "" : `#${encodeURIComponent(next)}`}`;
        // Keeping history.state matters: the Next router stores its own entry state there.
        window.history.replaceState(window.history.state, "", url);
      }}
      className={cn("scroll-mt-24 gap-5", className)}
    >
      <TabsList aria-label={label} wrap={wrap} className={listClassName}>
        {tabs.map((tab) => (
          <TabsTrigger key={tab.value} value={tab.value}>
            {tab.label}
            {tab.count !== undefined && tab.count !== null ? <span className="text-xs font-normal text-muted-foreground tabular-nums">{tab.count}</span> : null}
          </TabsTrigger>
        ))}
      </TabsList>
      {tabs.map((tab) => (
        <TabsContent key={tab.value} value={tab.value} forceMount data-hash-tab={tab.value} className="min-w-0 data-[state=inactive]:hidden">
          {tab.lazy && !opened.has(tab.value) ? null : tab.content}
        </TabsContent>
      ))}
    </Tabs>
  );
}
