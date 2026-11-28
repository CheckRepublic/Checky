import { AppLink } from "@/components/AppLink";
import { EmptyState } from "@/components/EmptyState";
import { Fold } from "@/components/Fold";
import { Mascot } from "@/components/Mascot";
import { PageHeader } from "@/components/PageHeader";
import { shellContainer, shellMain } from "@/components/shell";
import { getBriefing } from "@/components/views/Briefing";
import { getManifest, listRepos, resultsDir } from "@/lib/board";
import { getFindings } from "@/lib/findings";
import { formatInt } from "@/lib/format";
import { orgHref } from "@/lib/links";
import { navFor, orgNavFor } from "@/lib/nav";
import { getOrg, listOrgs } from "@/lib/org";
import { parsePersona, type Persona } from "@/lib/persona";
import type { OrgExport, OrgRef, RepoRef } from "@/lib/types";
import { cn } from "@/lib/utils";

import { HeroSearch, type HeroOrg, type HeroRepo } from "./HeroSearch";
import { HowItWorks } from "./HowItWorks";
import { ViewTiles } from "./ViewTiles";

interface RepoSummary extends HeroRepo {
  hasData: boolean;
  ranked: number;
  /** Title of the finding the briefing names first, else the top ranked finding. Empty when there is neither. */
  first: string;
  /** Whether `first` comes from the briefing, which is what "Fix first" claims. */
  fromBriefing: boolean;
}

async function summarise(repo: RepoRef, persona: Persona): Promise<RepoSummary> {
  const manifest = await getManifest(repo.name);
  const base = {
    name: repo.name,
    displayName: manifest?.display_name ?? repo.display_name,
    slug: (manifest?.github ?? repo.github ?? "").replace(/^https?:\/\/(www\.)?github\.com\//, ""),
  };
  if (!manifest) return { ...base, hasData: false, ranked: 0, first: "", fromBriefing: false };

  // Same source as the "ranked" tab of /<repo>/findings at head, so the card and that page agree.
  const [findings, briefing] = await Promise.all([getFindings(repo.name), getBriefing(repo.name, persona)]);
  const fixFirst = briefing?.note.payload.fix_first;
  const entry = Array.isArray(fixFirst) ? (fixFirst[0] as Record<string, unknown> | undefined) : undefined;
  const briefed = typeof entry?.title === "string" ? entry.title : "";

  return {
    ...base,
    hasData: true,
    ranked: findings.ranked.length,
    first: briefed || (findings.ranked[0]?.title ?? ""),
    fromBriefing: briefed !== "",
  };
}

function RepoCard({ repo, persona }: { repo: RepoSummary; persona: Persona }) {
  return (
    <AppLink
      href={`/${repo.name}`}
      className={cn(
        "group flex min-w-0 flex-col gap-6 rounded-lg bg-card p-5 text-foreground no-underline shadow-card transition-[box-shadow,translate] hover:-translate-y-0.5 hover:text-foreground hover:shadow-lg",
        "outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
      )}
    >
      <div className="flex items-start justify-between gap-4">
        <div className="flex min-w-0 flex-col gap-1 pt-1">
          <h3 className="truncate text-xl leading-tight font-bold">{repo.displayName}</h3>
          {repo.slug ? <span className="truncate font-mono text-base text-muted-foreground">{repo.slug}</span> : null}
        </div>
        {repo.hasData ? (
          <div className="flex shrink-0 flex-col items-end">
            <span className="font-sans text-[40px] leading-none font-bold tabular-nums">{formatInt(repo.ranked)}</span>
            <span className="mt-1 text-base text-muted-foreground">{repo.ranked === 1 ? "finding" : "findings"}</span>
          </div>
        ) : null}
      </div>

      <p className="mt-auto flex min-w-0 items-center gap-2.5 text-base">
        {repo.fromBriefing ? (
          <>
            <span className="shrink-0 rounded-full bg-secondary px-2.5 py-1 text-sm font-bold text-secondary-foreground">
              {persona === "newcomer" ? "Know first" : "Fix first"}
            </span>
            <span className="truncate">{repo.first}</span>
          </>
        ) : (
          // Without a briefing nothing says what to fix first, so the card does not claim it either.
          <span className="truncate text-muted-foreground">
            {repo.first ? `Top finding: ${repo.first}` : repo.hasData ? "Open the overview" : "No data yet. Run checky run for it."}
          </span>
        )}
      </p>
    </AppLink>
  );
}

/** Repositories of an org shown next to its card before "Show all". */
const ORG_OPEN = 5;

interface OrgSummary {
  ref: OrgRef;
  rollup: OrgExport | null;
  members: RepoSummary[];
}

function OrgCard({ org }: { org: OrgSummary }) {
  const { ref, rollup } = org;
  const repos = rollup?.totals.repos ?? ref.repos.length;
  const links = rollup?.totals.edges ?? 0;
  const capped = rollup?.repos.some((repo) => repo.findings.at_cap.length > 0) ?? false;
  return (
    <AppLink
      href={orgHref(ref.name)}
      className={cn(
        "group flex min-w-0 flex-col gap-6 rounded-lg bg-card p-5 text-foreground no-underline shadow-card transition-[box-shadow,translate] hover:-translate-y-0.5 hover:text-foreground hover:shadow-lg",
        "outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
      )}
    >
      <div className="flex items-start justify-between gap-4">
        <div className="flex min-w-0 flex-col gap-1 pt-1">
          <h3 className="truncate text-xl leading-tight font-bold">All of {ref.display_name}</h3>
          <span className="truncate text-base text-muted-foreground">
            {formatInt(repos)} {repos === 1 ? "repository" : "repositories"}
            {ref.github ? <span className="font-mono"> · {ref.github}</span> : null}
          </span>
        </div>
        {rollup ? (
          <div className="flex shrink-0 flex-col items-end">
            <span className="font-sans text-[40px] leading-none font-bold tabular-nums">{formatInt(rollup.totals.ranked)}</span>
            <span className="mt-1 text-base text-muted-foreground">{capped ? "findings or more" : rollup.totals.ranked === 1 ? "finding" : "findings"}</span>
          </div>
        ) : null}
      </div>
      <p className="mt-auto truncate text-base text-muted-foreground">
        {rollup
          ? links > 0
            ? `${formatInt(links)} ${links === 1 ? "link" : "links"} between its repositories`
            : "No links between its repositories"
          : "No summary yet. Run checky org export for it."}
      </p>
    </AppLink>
  );
}

export default async function HomePage(props: PageProps<"/">) {
  const [repos, orgRefs, search] = await Promise.all([listRepos(), listOrgs(), props.searchParams]);
  const persona = parsePersona(search.persona);

  if (repos.length === 0) {
    return (
      <main className={shellMain}>
        <div className="flex flex-col gap-6">
          <PageHeader title="Your repositories" />
          <EmptyState title="No export found" command="checky run">
            <p>
              The dashboard reads <code>index.json</code> from <code>{resultsDir()}</code> and found no repository there. Run the
              analysis, or set <code>CHECKY_RESULTS_DIR</code> to the folder with the export.
            </p>
          </EmptyState>
        </div>
      </main>
    );
  }

  const summaries = await Promise.all(repos.map((repo) => summarise(repo, persona)));
  const byName = new Map(summaries.map((summary) => [summary.name, summary]));
  const orgs: OrgSummary[] = await Promise.all(
    orgRefs.map(async (ref) => ({
      ref,
      rollup: await getOrg(ref.name),
      members: ref.repos.flatMap((name) => byName.get(name) ?? []),
    })),
  );
  const grouped = new Set(orgRefs.flatMap((ref) => ref.repos));
  const loose = summaries.filter((repo) => !grouped.has(repo.name));
  const heroRepos: HeroRepo[] = summaries.map(({ name, displayName, slug }) => ({ name, displayName, slug }));
  const heroOrgs: HeroOrg[] = orgs.map(({ ref, rollup }) => ({ name: ref.name, displayName: ref.display_name, repos: rollup?.totals.repos ?? ref.repos.length }));
  const count = loose.length;
  // The hero select starts on the first org when there is one, else on the first repository, so the tiles
  // below start there too.
  const startOrg = orgs[0];
  const start = startOrg ? undefined : summaries.find((repo) => repo.hasData);
  const startManifest = start ? await getManifest(start.name) : null;
  const tiles = startOrg
    ? { displayName: startOrg.ref.display_name, links: orgNavFor(startOrg.ref.name) }
    : start
      ? { displayName: start.displayName, links: navFor(start.name, startManifest?.kinds ?? {}) }
      : null;

  return (
    <main className="min-w-0 pb-16">
      {/* Continues the header's blue; the search pill below hangs half over its lower edge (pb = half the pill + air). */}
      <section className="bg-brand text-brand-foreground">
        <div className={cn(shellContainer, "flex items-center gap-8 pt-9 pb-[84px] sm:pt-12 md:pb-[96px]")}>
          <div className="flex min-w-0 flex-1 flex-col gap-4 sm:gap-5">
            <h1 className="text-[32px] leading-tight font-normal tracking-[-0.01em] sm:text-[38px] lg:text-[44px]">What should we fix first?</h1>
            <p className="text-base leading-relaxed text-brand-foreground/90 sm:text-lg lg:text-[19px]">
              {orgs.length > 0 ? "Checky reads your Git repositories and ranks what needs attention in each." : "Checky reads a Git repository and ranks what needs attention."}
              <br className="max-sm:hidden" /> Every statement it makes leads back to the lines of code behind it.
            </p>
          </div>
          {/* The artwork has a transparent background, so it sits straight on the hero colour like Check24's product art. */}
          <div className="shrink-0 max-sm:hidden">
            <Mascot mood="waving" size={190} label="Checky" />
          </div>
        </div>
      </section>

      <div className={cn(shellContainer, "relative -mt-12 md:-mt-9")}>
        <HeroSearch repos={heroRepos} orgs={heroOrgs} action={persona === "newcomer" ? "What do I learn first?" : "What do I fix first?"} />
      </div>

      {orgs.map((org) => {
        // A large org shows the repositories with the most findings; the rest wait behind one fold.
        const big = org.members.length > ORG_OPEN + 1;
        const open = big ? [...org.members].sort((a, b) => b.ranked - a.ranked || a.displayName.localeCompare(b.displayName)).slice(0, ORG_OPEN) : org.members;
        const rest = big ? org.members.filter((repo) => !open.includes(repo)) : [];
        const repos = org.rollup?.totals.repos ?? org.ref.repos.length;
        return (
          <section key={org.ref.name} className={cn(shellContainer, "mt-12 flex flex-col gap-5")} aria-labelledby={`org-${org.ref.name}-heading`}>
            <div className="flex flex-col gap-1">
              <h2 id={`org-${org.ref.name}-heading`} className="text-[22px] leading-tight font-semibold sm:text-2xl">
                {org.ref.display_name}
              </h2>
              <p className="text-base text-muted-foreground">
                {repos === 1 ? "One repository so far: its findings and trends." : `${formatInt(repos)} repositories analysed together: findings, trends and which repository uses which.`}
              </p>
            </div>
            <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3 lg:gap-6">
              <OrgCard org={org} />
              {open.map((repo) => (
                <RepoCard key={repo.name} repo={repo} persona={persona} />
              ))}
            </div>
            {rest.length > 0 ? (
              <Fold summary={`Show all ${formatInt(org.members.length)} repositories`} className="[&>summary]:text-base" contentClassName="mt-5">
                <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3 lg:gap-6">
                  {rest.map((repo) => (
                    <RepoCard key={repo.name} repo={repo} persona={persona} />
                  ))}
                </div>
              </Fold>
            ) : null}
          </section>
        );
      })}

      {loose.length > 0 ? (
        <section className={cn(shellContainer, "mt-12 flex flex-col gap-5")} aria-labelledby="repos-heading">
          <h2 id="repos-heading" className="text-[22px] leading-tight font-semibold sm:text-2xl">
            {orgs.length > 0
              ? "Other repositories"
              : count === 1
                ? "One repository, analysed by Checky"
                : `${formatInt(count)} repositories, analysed by Checky`}
          </h2>
          <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3 lg:gap-6">
            {loose.map((repo) => (
              <RepoCard key={repo.name} repo={repo} persona={persona} />
            ))}
          </div>
        </section>
      ) : null}

      {tiles ? <ViewTiles displayName={tiles.displayName} links={tiles.links} /> : null}
      <HowItWorks />
    </main>
  );
}
