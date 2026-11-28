"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, type ComponentProps } from "react";

import { PERSONA_PARAM, parsePersona, withPersona } from "@/lib/persona";

type AppLinkProps = Omit<ComponentProps<typeof Link>, "href"> & { href: string };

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
