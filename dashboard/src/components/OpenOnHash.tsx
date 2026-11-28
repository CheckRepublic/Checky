"use client";

import { useEffect } from "react";

/**
 * Opens the folded entry the address points at. A link to "#adr-<id>" scrolls to the entry, and a browser
 * opens a <details> only when the target lies inside it. Here the target is the entry around the fold, so
 * a jump from the time strip or from a related decision would land on a closed card.
 */
export function OpenOnHash({ prefix }: { prefix: string }) {
  useEffect(() => {
    const open = () => {
      const id = decodeURIComponent(window.location.hash.slice(1));
      if (!id.startsWith(prefix)) return;
      const fold = document.getElementById(id)?.querySelector("details");
      if (fold) fold.open = true;
    };
    open();
    window.addEventListener("hashchange", open);
    return () => window.removeEventListener("hashchange", open);
  }, [prefix]);
  return null;
}
