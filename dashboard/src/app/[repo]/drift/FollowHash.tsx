"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useRef } from "react";

/**
 * The expand links of this page change a search param and keep an anchor, for example
 * `?show=` with `#usages`. A client navigation writes that hash with pushState, which fires no
 * hashchange, so HashTabs would fall back to the default tab of the new params and leave the
 * reader on another tab. Replaying the event after each param change keeps the tab of the anchor.
 */
export function FollowHash() {
  const params = useSearchParams();
  const query = params.toString();
  const first = useRef(true);

  useEffect(() => {
    // HashTabs reads the hash itself on mount.
    if (first.current) {
      first.current = false;
      return;
    }
    if (window.location.hash) window.dispatchEvent(new HashChangeEvent("hashchange"));
  }, [query]);

  return null;
}
