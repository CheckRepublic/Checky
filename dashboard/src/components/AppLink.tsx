"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, type ComponentPropsWithRef } from "react";

import { PERSONA_PARAM, parsePersona, withPersona } from "@/lib/persona";

// ref and every other prop pass straight through, so AppLink works as the
// asChild child of a menu item or button (Slot hands it ref, handlers and data-*).
type AppLinkProps = Omit<ComponentPropsWithRef<typeof Link>, "href"> & { href: string };

function PersonaAwareLink({ href, ...rest }: AppLinkProps) {
  const persona = parsePersona(useSearchParams().get(PERSONA_PARAM));
  return <Link href={withPersona(href, persona)} {...rest} />;
}

/** Internal link that keeps the chosen persona in the URL. Use it for every link inside the app. */
export function AppLink(props: AppLinkProps) {
  return (
    <Suspense fallback={<Link {...props} />}>
      <PersonaAwareLink {...props} />
    </Suspense>
  );
}
