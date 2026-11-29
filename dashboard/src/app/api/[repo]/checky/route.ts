import { getBriefing } from "@/components/views/Briefing";
import { askedQuestions } from "@/lib/ask";
import { getManifest, getNotes, listRepos } from "@/lib/board";
import { TOUR_ORDER, tourLine, type TourFacts, type TourNav } from "@/lib/checkyGuide";
import type { CheckyInfo, CheckyTourStop } from "@/lib/checkyTypes";
import { loadDecisions } from "@/lib/decisions";
import { driftCounts, driftItems, listPairs, pickPair } from "@/lib/drift";
import { getFindingIndex, getFindings } from "@/lib/findings";
import { getModuleGraph } from "@/lib/graph";
import { findingHref } from "@/lib/links";
import { navFor } from "@/lib/nav";
import { isRecord, num, rec, str } from "@/lib/payload";
import { parsePersona, type Persona } from "@/lib/persona";
import { pickSnapshot } from "@/lib/snapshots";
import { comparisonPhrase, getToday } from "@/lib/today";
import type { Manifest } from "@/lib/types";
import { canAsk, currentViewer } from "@/lib/viewer";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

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

/** The cohort report the page "Before/after" shows (app/[repo]/bonus/page.tsx): the newest one whose cutoff lies in its pair. */
async function cohortFacts(repo: string): Promise<TourFacts> {
  const [reports, pairs] = await Promise.all([getNotes(repo, "cohort.report"), listPairs(repo)]);
  const byFrame = new Map(pairs.map((pair) => [pair.frame, pair]));
  const report = [...reports]
    .sort((a, b) => b.valid_from.localeCompare(a.valid_from) || a.id.localeCompare(b.id))
    .find((note) => {
      const pair = byFrame.get(note.frame);
      if (!pair?.from || !pair.to) return true;
      const cutoff = Date.parse(str(note.payload.cutoff));
      return Date.parse(pair.from.date) < cutoff && cutoff <= Date.parse(pair.to.date);
    });
  if (!report) return { count: null };
  const periods = rec(report.payload.periods);
  const match = /^(\d{4})-(\d{2})/.exec(str(report.payload.cutoff));
  const month = match ? `${MONTHS[Number(match[2]) - 1] ?? ""} ${match[1]}`.trim() : undefined;
  return { count: num(rec(periods.before).changes), after: num(rec(periods.after).changes), month };
}

/**
 * The counts behind the line of one stop. Each is computed the way the page of the stop computes the
 * number it shows, for the snapshot or pair the page opens with. null: the page has no such count.
 */
async function tourFacts(repo: string, manifest: Manifest, persona: Persona, nav: TourNav): Promise<TourFacts | null> {
  switch (nav) {
    case "briefing": {
      // The start page decides the same way (app/[repo]/page.tsx): the briefing of the day, an older briefing, or the overview.
      const [today, briefing] = await Promise.all([getToday(repo, persona), getBriefing(repo, persona)]);
      if (today?.briefing) return { count: today.facts.window.changes, since: comparisonPhrase(today.facts) };
      if (!briefing) return { count: (await getFindings(repo)).ranked.length, overview: true };
      // An older briefing: he reads its first box.
      return null;
    }
    case "insights":
      // The page is charts: no single count stands for it, so he says the fixed line of the page.
      return { count: null };
    case "findings":
      return { count: (await getFindings(repo)).ranked.length };
    case "drift": {
      const pair = pickPair(await listPairs(repo));
      if (!pair) return { count: null };
      const items = (await driftItems(repo, pair)).filter((item) => item.type !== "api_path_unresolved");
      return { count: driftCounts(manifest, pair, items).total };
    }
    case "map":
      return { count: (await getModuleGraph(repo, pickSnapshot(manifest)?.label))?.modules.length ?? null };
    case "adrs": {
      const { decisions } = await loadDecisions(repo);
      return {
        count: decisions.length,
        documented: decisions.filter((decision) => decision.origin === "documented").length,
        derived: decisions.filter((decision) => decision.origin === "derived").length,
      };
    }
    case "bonus":
      return cohortFacts(repo);
    case "team":
      return { count: null };
    case "runs":
      return { count: manifest.runs.length };
  }
}

/** A line for each view of the tour the repository has, in the order of the tab bar. */
async function tour(repo: string, manifest: Manifest | null, persona: Persona): Promise<CheckyTourStop[]> {
  if (!manifest) return [];
  const shown = new Set(navFor(repo, manifest.kinds).map((link) => link.id));
  const stops = await Promise.all(
    TOUR_ORDER.filter((nav) => shown.has(nav)).map(async (nav) => {
      const facts = await tourFacts(repo, manifest, persona, nav);
      return facts ? { nav, line: tourLine(nav, facts) } : null;
    }),
  );
  return stops.filter((stop) => stop !== null);
}

/** The saved questions the bubble offers: the ones with an answer, newest first (askedQuestions). */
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
  const [briefing, first, saved, stops] = await Promise.all([getBriefing(repo, persona), fixFirst(repo, persona), savedQuestions(repo), tour(repo, manifest, persona)]);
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
