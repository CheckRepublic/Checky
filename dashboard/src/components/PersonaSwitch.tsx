"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { DEFAULT_PERSONA, PERSONA_PARAM, PERSONAS, parsePersona, type Persona } from "@/lib/persona";

import styles from "./PersonaSwitch.module.css";

function Options({ pathname, query, active }: { pathname: string; query: string; active: Persona }) {
  const href = (persona: Persona) => {
    const params = new URLSearchParams(query);
    if (persona === DEFAULT_PERSONA) params.delete(PERSONA_PARAM);
    else params.set(PERSONA_PARAM, persona);
    const text = params.toString();
    return text ? `${pathname}?${text}` : pathname;
  };

  return (
    <div className={styles.options}>
      {PERSONAS.map((persona) => (
        <Link
          key={persona.id}
          href={href(persona.id)}
          scroll={false}
          className={styles.option}
          aria-current={persona.id === active ? "true" : undefined}
          title={persona.question}
        >
          {persona.label}
        </Link>
      ))}
    </div>
  );
}

function Live() {
  const pathname = usePathname();
  const params = useSearchParams();
  return <Options pathname={pathname} query={params.toString()} active={parsePersona(params.get(PERSONA_PARAM))} />;
}

/** Chooses the reading role. The choice is the search param "persona" and stays on every link. */
export function PersonaSwitch() {
  return (
    <nav className={styles.persona} aria-label="Persona">
      <span className={styles.label}>Reading as</span>
      <Suspense fallback={<Options pathname="/" query="" active={DEFAULT_PERSONA} />}>
        <Live />
      </Suspense>
    </nav>
  );
}
