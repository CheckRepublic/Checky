import { Building2Icon, LogOutIcon } from "lucide-react";

import { authEnabled } from "@/lib/auth";
import { getManifest, listRepos } from "@/lib/board";
import { formatDate, headSnapshot, shortCommit } from "@/lib/format";
import { orgHref } from "@/lib/links";
import { navFor, orgNavFor } from "@/lib/nav";
import { getOrg, listOrgs } from "@/lib/org";
import { orgsContaining } from "@/lib/orgModel";
import { cn } from "@/lib/utils";
import { currentViewer } from "@/lib/viewer";

import { AppLink } from "./AppLink";
import { AskPill } from "./AskPill";
import { AuthorLegend } from "./AuthorLegend";
import { Logo } from "./Logo";
import { MainNav } from "./MainNav";
import { PersonaSwitch } from "./PersonaSwitch";
import { RepoSwitcher } from "./RepoSwitcher";
import { brandFocus, brandGhost, headerItem, headerItemLabel, shellContainer } from "./shell";
import { ThemeToggle } from "./ThemeToggle";

/**
 * The brand header. Row one: logo, the Ask field and the icon items. Row two,
 * only inside a repository or an org: its views as chips and the snapshot (of
 * a repo) or the date of the rollup (of an org). A repo of an org links back to
 * the org at the start of that row, with its name even on a phone: an icon alone does not say where it leads.
 * Without a repository (the home routes) the page below continues the blue as
 * its hero, so the bar draws no closing hairline there. With login on, the
 * icon items end with the logout button.
 */
export async function TopBar({ repo, org }: { repo?: string; org?: string }) {
  const inside = Boolean(repo || org);
  const [repos, orgs, manifest, rollup, viewer] = await Promise.all([
    listRepos(),
    listOrgs(),
    repo ? getManifest(repo) : Promise.resolve(null),
    org ? getOrg(org) : Promise.resolve(null),
    currentViewer(),
  ]);
  // What the switcher needs to keep the current view and to mark repos without data. Manifests and
  // summaries are in the file cache, so reading all of them for the menu is cheap.
  const [manifests, rollups] = inside ? await Promise.all([Promise.all(repos.map((entry) => getManifest(entry.name))), Promise.all(orgs.map((entry) => getOrg(entry.name)))]) : [[], []];
  const views: Record<string, string[]> = {};
  const states: Record<string, "failed" | "missing"> = {};
  repos.forEach((entry, index) => {
    const kinds = manifests[index]?.kinds;
    if (kinds) views[entry.name] = navFor(entry.name, kinds).map((link) => link.href.slice(`/${entry.name}`.length));
    else states[entry.name] = "missing";
  });
  for (const summary of rollups) for (const member of summary?.repos ?? []) if (member.status === "failed") states[member.name] = "failed";
  const role = authEnabled() ? viewer?.role : undefined;
  const snapshot = headSnapshot(manifest);
  const links = repo ? navFor(repo, manifest?.kinds ?? {}) : org ? orgNavFor(org) : [];
  const ask = links.find((link) => link.search);
  const repoName = repos.find((entry) => entry.name === repo)?.display_name ?? repo ?? "";
  const memberOf = repo ? orgsContaining(orgs, repo) : [];
  const orgRef = org ? orgs.find((entry) => entry.name === org) : undefined;
  const root = repo ? `/${repo}` : org ? orgHref(org) : "";

  return (
    <header className={cn("bg-brand text-brand-foreground", inside && "border-b border-brand-foreground/20")}>
      <div className={cn(shellContainer, "flex h-16 items-center sm:h-[84px] gap-2 sm:gap-4 lg:gap-8")}>
        <AppLink href="/" title="All repositories" className={cn("-ml-1 shrink-0 rounded-md p-1 text-brand-foreground hover:text-brand-foreground", brandFocus)}>
          <Logo title="Checky, all repositories" className="h-7 sm:h-9 lg:h-11" />
        </AppLink>

        <div className="flex min-w-0 flex-1 items-center max-[900px]:justify-end">{ask ? <AskPill href={ask.href} repoName={repoName} /> : null}</div>

        <div className="-mr-2 flex shrink-0 items-center gap-0.5 sm:gap-1 lg:gap-2">
          {inside ? <RepoSwitcher repos={repos} orgs={orgs} current={repo} currentOrg={org} views={views} states={states} /> : null}
          <PersonaSwitch />
          {repo ? <AuthorLegend /> : null}
          <ThemeToggle label="Theme" labelClassName={headerItemLabel} className={cn(headerItem, brandGhost, brandFocus)} />
          {role ? (
            <form method="post" action="/logout" className="contents">
              <button type="submit" title={`Logged in as ${role}`} className={cn(headerItem, brandGhost, brandFocus)}>
                <LogOutIcon aria-hidden="true" />
                <span className={headerItemLabel}>Log out</span>
              </button>
            </form>
          ) : null}
        </div>
      </div>

      {inside ? (
        <div className={cn(shellContainer, "flex h-12 items-center gap-4 pb-1")}>
          {memberOf.length > 0 ? (
            <div className="-mx-1 flex shrink-0 items-center gap-1 px-1 py-1.5">
              {memberOf.map((entry) => (
                <AppLink
                  key={entry.name}
                  href={orgHref(entry.name)}
                  title={`All repositories of ${entry.display_name}`}
                  className={cn(
                    "inline-flex h-8 items-center gap-1.5 rounded-[20px] px-2.5 text-base whitespace-nowrap text-brand-foreground no-underline hover:bg-brand-foreground/10 hover:text-brand-foreground [&_svg]:size-[18px]",
                    brandFocus,
                  )}
                >
                  <Building2Icon aria-hidden="true" />
                  <span className="max-w-40 truncate max-sm:max-w-24">{entry.display_name}</span>
                </AppLink>
              ))}
              <span className="ml-1 h-5 w-px bg-brand-foreground/30" aria-hidden="true" />
            </div>
          ) : null}
          {/*
            Only the chips scroll sideways, inside their own box, so a narrow
            screen never widens the page. The scrollbar is hidden because the row
            is short and the cut-off chip makes the overflow obvious. The padding
            keeps the focus outline of the chips inside the clipping box.
          */}
          <div className="-mx-1 min-w-0 flex-1 overflow-x-auto px-1 py-1.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
            <MainNav root={root} links={links} />
          </div>
          {snapshot ? (
            <span
              className="shrink-0 text-xs whitespace-nowrap text-brand-foreground/75 tabular-nums max-lg:hidden"
              title={`Snapshot ${snapshot.label}, commit ${snapshot.commit}`}
            >
              {[snapshot.label, shortCommit(snapshot.commit), formatDate(snapshot.date)].filter(Boolean).join(" · ")}
            </span>
          ) : null}
          {org && rollup?.generated_at ? (
            <span className="shrink-0 text-xs whitespace-nowrap text-brand-foreground/75 tabular-nums max-lg:hidden" title={`Summary of ${orgRef?.display_name ?? org} updated ${rollup.generated_at}`}>
              {[`${rollup.repos.length} ${rollup.repos.length === 1 ? "repository" : "repositories"}`, `updated ${formatDate(rollup.generated_at)}`].join(" · ")}
            </span>
          ) : null}
        </div>
      ) : null}
    </header>
  );
}
