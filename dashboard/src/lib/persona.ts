// The persona is a reading role. It lives in the search param "persona".

export const PERSONAS = [
  {
    id: "cto",
    label: "CTO",
    question: "What needs my attention today? Is it getting better or worse?",
  },
  {
    id: "developer",
    label: "Developer",
    question: "What is going on in my area, and what did my changes cause?",
  },
  {
    id: "newcomer",
    label: "Newcomer",
    question: "How does the system fit together?",
  },
  {
    id: "architect",
    label: "Architect",
    question: "Where does the code deviate from the decisions?",
  },
] as const;

export type Persona = (typeof PERSONAS)[number]["id"];

export const PERSONA_PARAM = "persona";
export const DEFAULT_PERSONA: Persona = "cto";

export function parsePersona(value: string | string[] | null | undefined): Persona {
  const single = Array.isArray(value) ? value[0] : value;
  return PERSONAS.find((persona) => persona.id === single)?.id ?? DEFAULT_PERSONA;
}

export function personaInfo(persona: Persona): (typeof PERSONAS)[number] {
  return PERSONAS.find((entry) => entry.id === persona) ?? PERSONAS[0];
}

/** Adds the persona to an internal href. The default persona keeps the URL clean. */
export function withPersona(href: string, persona: Persona): string {
  if (persona === DEFAULT_PERSONA) return href;
  const [pathAndQuery = "", hash] = href.split("#");
  const [pathname = "", queryString] = pathAndQuery.split("?");
  const params = new URLSearchParams(queryString ?? "");
  params.set(PERSONA_PARAM, persona);
  return `${pathname}?${params.toString()}${hash ? `#${hash}` : ""}`;
}
