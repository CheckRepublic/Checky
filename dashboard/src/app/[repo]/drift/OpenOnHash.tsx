"use client";

import { useEffect } from "react";

/**
 * Scrolls to the element the URL hash names and opens it when it is a closed <details>. Browsers only
 * open a fold on their own when the target lies inside it, and links such as `#worse` name the fold
 * itself. FollowHash replays hashchange after a client navigation, so this follows those too.
 */
export function OpenOnHash({ ids }: { /** Space-separated ids of the anchors. */ ids: string }) {
  useEffect(() => {
    const wanted = ids.split(" ");
    const open = () => {
      const hash = decodeURIComponent(window.location.hash.slice(1));
      if (!wanted.includes(hash)) return;
      const element = document.getElementById(hash);
      if (!element) return;
      if (element instanceof HTMLDetailsElement) element.open = true;
      element.scrollIntoView({ block: "start" });
    };
    open();
    window.addEventListener("hashchange", open);
    return () => window.removeEventListener("hashchange", open);
  }, [ids]);
  return null;
}
