// The line a model writes about a box of this page (docs/adr/0305): the box as the model gets it, and its
// line with a wait limit. The tour, the walk, a drop and the notice all ask here.

import { describeBox } from "@/lib/checkyBoxes";
import { viewOf } from "@/lib/checkyGuide";
import { explainWithin, knownLine, type ExplainBox } from "@/lib/checkyExplainClient";
import { PERSONA_PARAM, parsePersona } from "@/lib/persona";

export interface BoxAsk {
  /** The line when this tab has it already: he says it at once. */
  ready: string | null;
  /** The line, or null when none came within WAIT_MS or it failed: then he says the line of the box. */
  line: Promise<string | null>;
}

/** A box read for a prefetch is sent the same way on arrival, so both hit one cached line. */
const READ_MS = 60_000;
const read = new WeakMap<HTMLElement, { box: ExplainBox; at: number }>();

/** The box as the model gets it: the title, the box context of describeBox with every chart summary whole, and the page. */
function boxOf(element: HTMLElement, page: string): ExplainBox {
  const known = read.get(element);
  if (known && known.box.page === page && performance.now() - known.at < READ_MS) return known.box;
  const { title, context, charts } = describeBox(element);
  // The context shortens the second chart on; the model gets each summary whole.
  const missing = charts.filter((summary) => !context.includes(summary)).map((summary) => `Chart: ${summary}`);
  const box = { title, text: [context, ...missing].join("\n"), page };
  read.set(element, { box, at: performance.now() });
  return box;
}

/**
 * Asks for the line of a box of this page, with the repository, the page and the role of the address.
 * null for a box without a title or a page outside a repository: he says the line of the box.
 */
export function askLine(element: HTMLElement): BoxAsk | null {
  const { repo, view } = viewOf(window.location.pathname);
  if (repo === null) return null;
  const persona = parsePersona(new URLSearchParams(window.location.search).get(PERSONA_PARAM));
  const box = boxOf(element, view);
  if (!box.title) return null;
  return { ready: knownLine(repo, box, persona), line: explainWithin(repo, box, persona) };
}
