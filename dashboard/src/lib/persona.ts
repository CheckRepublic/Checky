// The persona is a reading role: a set of questions, not a set of permissions (docs/roles.md).
// It lives in the search param "persona". The questions are the ones of config/personas.yaml, which also holds
// the rest of the profile of a role. The role menu shows the names only (docs/adr/0333).

export const PERSONAS = [
  {
    id: "cto",
    label: "CTO",
    question: "Is the project better than before? Did we break anything? Do we still see the code we ship? What do I have to raise with my team?",
  },
  {
    id: "engineer",
    label: "Engineer",
    question: "What changed in the code I work in? Which change do I read before I touch that code? Who uses my module in a new way? Where does the code break a rule or a decision?",
  },
] as const;

/** The roles before the two above. A link or a note that still names one of them is read as the Engineer. */
const EARLIER_ROLES = new Map([
  ["developer", "Developer"],
  ["newcomer", "Newcomer"],
  ["architect", "Architect"],
]);

export type Persona = (typeof PERSONAS)[number]["id"];

export const PERSONA_PARAM = "persona";
export const DEFAULT_PERSONA: Persona = "cto";

export function parsePersona(value: string | string[] | null | undefined): Persona {
  const single = Array.isArray(value) ? value[0] : value;
  if (single && EARLIER_ROLES.has(single)) return "engineer";
  return PERSONAS.find((persona) => persona.id === single)?.id ?? DEFAULT_PERSONA;
}

/** The name of a role id for a line of text. Notes written before the two roles still carry an earlier id. */
export function personaLabel(id: string): string {
  return PERSONAS.find((persona) => persona.id === id)?.label ?? EARLIER_ROLES.get(id) ?? (id || "unknown");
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
