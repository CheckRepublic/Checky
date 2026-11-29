import { EmptyState } from "@/components/EmptyState";
import { Mascot } from "@/components/Mascot";
import { PageStack } from "@/components/PageGrid";
import { PageHeader } from "@/components/PageHeader";
import { shellContainer, shellMain } from "@/components/shell";
import { getManifest, listRepos, resultsDir } from "@/lib/board";
import { parsePersona } from "@/lib/persona";
import { cn } from "@/lib/utils";

import { HeroSearch, type HeroRepo } from "./HeroSearch";
import { HowItWorks } from "./HowItWorks";
import { ViewTiles } from "./ViewTiles";

export default async function HomePage(props: PageProps<"/">) {
  const [repos, search] = await Promise.all([listRepos(), props.searchParams]);
  const persona = parsePersona(search.persona);

  if (repos.length === 0) {
    return (
      <main className={shellMain}>
        <PageStack>
          <PageHeader title="Your repositories" />
          <EmptyState title="No export found" command="checky run">
            <p>
              The dashboard reads <code>index.json</code> from <code>{resultsDir()}</code> and found no repository there. Run the
              analysis, or set <code>CHECKY_RESULTS_DIR</code> to the folder with the export.
            </p>
          </EmptyState>
        </PageStack>
      </main>
    );
  }

  const manifests = await Promise.all(repos.map((repo) => getManifest(repo.name)));
  const heroRepos: HeroRepo[] = repos.map((repo, index) => ({
    name: repo.name,
    displayName: manifests[index]?.display_name ?? repo.display_name,
    slug: (manifests[index]?.github ?? repo.github ?? "").replace(/^https?:\/\/(www\.)?github\.com\//, ""),
  }));
  // The hero select starts on the first repository, so the tiles below start with the first one that has data.
  const startIndex = manifests.findIndex((manifest) => manifest !== null);
  const start = startIndex === -1 ? null : heroRepos[startIndex];

  return (
    <main className="min-w-0 pb-16">
      {/* Continues the header's blue; the search pill below hangs half over its lower edge (pb = half the pill + air). */}
      <section className="bg-brand text-brand-foreground">
        <div className={cn(shellContainer, "flex items-center gap-8 pt-9 pb-[84px] sm:pt-12 md:pb-[96px]")}>
          <div className="flex min-w-0 flex-1 flex-col gap-4 sm:gap-5">
            <h1 className="text-[32px] leading-tight font-normal tracking-[-0.01em] sm:text-[38px] lg:text-[44px]">
              <span className="mb-1 block sm:mb-2">Hi.</span>
              <span className="block">What are we tackling first?</span>
            </h1>
            <p className="text-base leading-relaxed text-brand-foreground/90 sm:text-lg lg:text-[19px]">
              Checky reads a Git repository and ranks what needs attention.
              <br className="max-sm:hidden" /> Every statement it makes leads back to the lines of code behind it.
            </p>
          </div>
          {/* The artwork has a transparent background, so it sits straight on the hero colour like Check24's product art. */}
          <div className="shrink-0 max-sm:hidden">
            <Mascot mood="waving" size={190} label="Checky" perch />
          </div>
        </div>
      </section>

      <div className={cn(shellContainer, "relative -mt-12 md:-mt-9")}>
        <HeroSearch repos={heroRepos} action="What do I fix first?" />
      </div>

      {start ? <ViewTiles repo={start.name} displayName={start.displayName} kinds={manifests[startIndex]?.kinds ?? {}} persona={persona} /> : null}
      <HowItWorks />
    </main>
  );
}
