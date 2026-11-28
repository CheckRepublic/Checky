import { LogOutIcon } from "lucide-react";

import { authEnabled } from "@/lib/auth";
import { getManifest, listRepos } from "@/lib/board";
import { formatDate, headSnapshot, shortCommit } from "@/lib/format";
import { navFor } from "@/lib/nav";
import { cn } from "@/lib/utils";
import { currentViewer } from "@/lib/viewer";

import { AppLink } from "./AppLink";
import { AuthorLegend } from "./AuthorLegend";
import { Logo } from "./Logo";
import { MainNav } from "./MainNav";
import { PersonaSwitch } from "./PersonaSwitch";
import { RepoSwitcher } from "./RepoSwitcher";
import { brandFocus, brandGhost, headerItem, headerItemLabel, shellContainer } from "./shell";
import { ThemeToggle } from "./ThemeToggle";

/**
 * The brand header. Row one: logo, Checky's seat and the icon items. Row two,
 * only inside a repository: its views as chips and the snapshot.
 * Without a repository (the home routes) the page below continues the blue as
 * its hero, so the bar draws no closing hairline there. With login on, the
 * icon items end with the logout button.
 */
export async function TopBar({ repo }: { repo?: string }) {
  const [repos, manifest, viewer] = await Promise.all([listRepos(), repo ? getManifest(repo) : Promise.resolve(null), currentViewer()]);
  const role = authEnabled() ? viewer?.role : undefined;
  const snapshot = headSnapshot(manifest);
  const links = repo ? navFor(repo, manifest?.kinds ?? {}) : [];

  return (
    <header className={cn("bg-brand text-brand-foreground", repo && "border-b border-brand-foreground/20")}>
      <div className={cn(shellContainer, "flex h-16 items-center sm:h-[84px] gap-1 min-[420px]:gap-2 sm:gap-4 lg:gap-8")}>
        <AppLink href="/" title="All repositories" className={cn("-ml-1 shrink-0 rounded-md p-1 text-brand-foreground hover:text-brand-foreground", brandFocus)}>
          <Logo title="Checky, all repositories" className="h-5 min-[375px]:h-6 min-[420px]:h-7 sm:h-9 lg:h-11" />
        </AppLink>
        {/* Checky's seat: the companion draws him here, next to the logo (components/checky, docs/adr/0289).
            Below 420px the logo and the gaps get a little smaller, so the seat fits beside the icon items.
            There is no Ask field: to ask, one clicks Checky (docs/adr/0291). */}
        <span data-checky-home="" aria-hidden="true" className="sm:-ml-2 lg:-ml-5" />

        <div className="min-w-0 flex-1" />

        <div className="-mr-2 flex shrink-0 items-center gap-0.5 sm:gap-1 lg:gap-2">
          {repo ? <RepoSwitcher repos={repos} current={repo} /> : null}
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

      {repo ? (
        <div className={cn(shellContainer, "flex h-12 items-center gap-4 pb-1")}>
          {/*
            Only the chips scroll sideways, inside their own box, so a narrow
            screen never widens the page. The scrollbar is hidden because the row
            is short and the cut-off chip makes the overflow obvious. The padding
            keeps the focus outline of the chips inside the clipping box.
          */}
          <div className="-mx-1 min-w-0 flex-1 overflow-x-auto px-1 py-1.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
            <MainNav root={`/${repo}`} links={links} />
          </div>
          {snapshot ? (
            <span
              className="shrink-0 text-xs whitespace-nowrap text-brand-foreground/75 tabular-nums max-lg:hidden"
              title={`Snapshot ${snapshot.label}, commit ${snapshot.commit}`}
            >
              {[snapshot.label, shortCommit(snapshot.commit), formatDate(snapshot.date)].filter(Boolean).join(" · ")}
            </span>
          ) : null}
        </div>
      ) : null}
    </header>
  );
}
