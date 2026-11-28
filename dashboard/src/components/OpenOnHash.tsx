"use client";

import { useEffect } from "react";

/**
 * Opens the folded entry the address points at, and every folded group around it. A link to "#adr-<id>"
 * scrolls to the entry, and a browser opens a <details> only when the target lies inside it. Here the
 * target is the entry around its own fold, so a jump from the time strip or from a related decision
 * would land on a closed card, or on nothing when the group of the entry is folded.
 */
export function OpenOnHash({ prefix }: { prefix: string }) {
  useEffect(() => {
    const open = () => {
      const id = decodeURIComponent(window.location.hash.slice(1));
      if (!id.startsWith(prefix)) return;
      const target = document.getElementById(id);
      if (!target) return;
      // the entry may sit in a folded group (a year, the guesses): open every fold around it, then its own
      let closed = false;
      for (let parent = target.parentElement; parent; parent = parent.parentElement) {
        if (parent instanceof HTMLDetailsElement && !parent.open) {
          parent.open = true;
          closed = true;
        }
      }
      const fold = target.querySelector("details");
      if (fold) fold.open = true;
      // a target inside a closed fold has no place to scroll to, so the browser stayed where it was
      if (closed) target.scrollIntoView({ block: "start" });
    };
    open();
    window.addEventListener("hashchange", open);
    return () => window.removeEventListener("hashchange", open);
  }, [prefix]);
  return null;
}
