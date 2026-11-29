"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, type ReactNode } from "react";

import { shownTo, type NavLink } from "@/lib/nav";
import { DEFAULT_PERSONA, PERSONA_PARAM, parsePersona } from "@/lib/persona";

function Live({ link, children }: { link: NavLink; children: ReactNode }) {
  return shownTo(link, parsePersona(useSearchParams().get(PERSONA_PARAM))) ? children : null;
}

/** Renders a nav link of a server component only for the roles it is for: the role is a search param the server layout does not see. */
export function ShownTo({ link, children }: { link: NavLink; children: ReactNode }) {
  if (link.personas === null) return children;
  return <Suspense fallback={shownTo(link, DEFAULT_PERSONA) ? children : null}><Live link={link}>{children}</Live></Suspense>;
}
