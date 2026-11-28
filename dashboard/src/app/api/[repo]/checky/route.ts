import { getBriefing } from "@/components/views/Briefing";
import { askedQuestions } from "@/lib/ask";
import { getManifest, listRepos } from "@/lib/board";
import { PAGE_LINES, TOUR_ORDER } from "@/lib/checkyGuide";
import type { CheckyInfo, CheckyTourStop } from "@/lib/checkyTypes";
import { loadDecisions } from "@/lib/decisions";
import { driftCounts, driftItems, listPairs, pickPair } from "@/lib/drift";
import { getFindingIndex, getFindings } from "@/lib/findings";
import { formatInt } from "@/lib/format";
import { getModuleGraph } from "@/lib/graph";
import { findingHref } from "@/lib/links";
import { navFor } from "@/lib/nav";
import { isRecord, str } from "@/lib/payload";
import { parsePersona, type Persona } from "@/lib/persona";
import { pickSnapshot } from "@/lib/snapshots";
import type { Manifest } from "@/lib/types";
import { canAsk, currentViewer } from "@/lib/viewer";

type TourNav = (typeof TOUR_ORDER)[number];

const counted = (count: number, one: string, many: string) => `${formatInt(count)} ${count === 1 ? one : many}`;

/** The finding in the Checky callout of the briefing page: the first entry of fix_first that is in the export. */
async function fixFirst(repo: string, persona: Persona): Promise<CheckyInfo["fixFirst"]> {
  const [briefing, index] = await Promise.all([getBriefing(repo, persona), getFindingIndex(repo)]);
  const entries = briefing && Array.isArray(briefing.note.payload.fix_first) ? briefing.note.payload.fix_first : [];
  for (const raw of entries.filter(isRecord)) {
    const finding = index.byId.get(str(raw.ranked)) ?? index.byId.get(str(raw.finding));
    // The callout names the finding only when it has a note to point at.
    if (finding) return finding.ranked || finding.candidate ? { title: finding.title, href: findingHref(repo, finding.id) } : null;
  }
  return null;
}

/**
 * What Checky says at one stop of the tour. Each count is computed the way the page of the stop computes
 * the number it shows, for the snapshot or pair the page opens with. Without a count: the fixed line of the page.
 */
async function tourLine(repo: string, manifest: Manifest, nav: TourNav): Promise<string> {
  switch (nav) {
    case "map": {
      const modules = (await getModuleGraph(repo, pickSnapshot(manifest)?.label))?.modules.length ?? 0;
      return modules > 0 ? `${counted(modules, "module", "modules")}. An arrow means one uses the other.` : PAGE_LINES.map;
    }
    case "findings": {
      const ranked = (await getFindings(repo)).ranked.length;
      return ranked > 0 ? `${counted(ranked, "finding", "findings")}, ranked. Start at the top.` : PAGE_LINES.findings;
    }
    case "drift": {
      const pair = pickPair(await listPairs(repo));
      if (!pair) return PAGE_LINES.drift;
      const items = (await driftItems(repo, pair)).filter((item) => item.type !== "api_path_unresolved");
      const { total } = driftCounts(manifest, pair, items);
      return total > 0 ? `${counted(total, "thing", "things")} changed between the two snapshots.` : PAGE_LINES.drift;
    }
    case "adrs": {
      const { decisions } = await loadDecisions(repo);
      if (decisions.length === 0) return PAGE_LINES.adrs;
      const documented = decisions.filter((decision) => decision.origin === "documented").length;
      const derived = decisions.filter((decision) => decision.origin === "derived").length;
      const line = `${counted(decisions.length, "decision", "decisions")}.`;
      // The sentence about both kinds is true only when the repository has both.
      if (documented > 0 && derived > 0) return `${line} Some are written down, some I derived from the history.`;
      if (documented === decisions.length) return `${line} Written down in the repository.`;
      if (derived === decisions.length) return `${line} Derived from the history, none written down.`;
      return line;
    }
  }
}

async function tour(repo: string, manifest: Manifest | null): Promise<CheckyTourStop[]> {
  if (!manifest) return [];
  const shown = new Set(navFor(repo, manifest.kinds).map((link) => link.id));
  return Promise.all(TOUR_ORDER.filter((nav) => shown.has(nav)).map(async (nav) => ({ nav, line: await tourLine(repo, manifest, nav) })));
}

/** The saved questions the bubble offers: the ones with an answer, in the order of the Ask page. */
async function savedQuestions(repo: string): Promise<CheckyInfo["saved"]> {
  const answered = (await askedQuestions(repo)).filter(
    (question) => question.saved && question.text !== null && question.answer !== null && str(question.answer.payload.error) === "",
  );
  return answered.slice(0, 3).map((question) => ({ text: question.text ?? "", answerId: question.answer?.id ?? "" }));
}

// What the companion needs to know about a repo: his chips and the stops of his tour.
export async function GET(request: Request, context: RouteContext<"/api/[repo]/checky">) {
  // The proxy lets no request without a login through; the route checks it again (docs/adr/0228).
  const viewer = await currentViewer();
  if (!viewer) return Response.json({ error: "login required" }, { status: 401 });
  const { repo } = await context.params;
  const [repos, manifest] = await Promise.all([listRepos(), getManifest(repo)]);
  const entry = repos.find((known) => known.name === repo);
  if (!entry && !manifest) return Response.json({ error: "unknown repository" }, { status: 404 });

  const persona = parsePersona(new URL(request.url).searchParams.get("persona"));
  const [briefing, first, saved, stops] = await Promise.all([getBriefing(repo, persona), fixFirst(repo, persona), savedQuestions(repo), tour(repo, manifest)]);
  const info: CheckyInfo = {
    repo,
    displayName: manifest?.display_name ?? entry?.display_name ?? repo,
    canAsk: canAsk(viewer.role),
    // The start page decides the same way (app/[repo]/page.tsx).
    briefing: briefing !== null,
    fixFirst: first,
    saved,
    tour: stops,
  };
  return Response.json(info, { headers: { "cache-control": "no-store" } });
}
