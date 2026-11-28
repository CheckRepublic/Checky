import { notFound } from "next/navigation";

import { LiveReload } from "@/components/LiveReload";
import { SideNav } from "@/components/SideNav";
import { TopBar } from "@/components/TopBar";
import { getManifest, listRepos } from "@/lib/board";
import { authEnabled } from "@/lib/auth";
import { navFor } from "@/lib/nav";
import { currentViewer } from "@/lib/viewer";

import shell from "../shell.module.css";

export default async function RepoLayout(props: LayoutProps<"/[repo]">) {
  const { repo } = await props.params;
  const [repos, manifest, viewer] = await Promise.all([listRepos(), getManifest(repo), currentViewer()]);
  // A repo from index.json without a manifest is known but has no data yet: the pages show an empty state.
  if (!manifest && !repos.some((entry) => entry.name === repo)) notFound();

  return (
    <>
      <LiveReload repo={repo} stamp={manifest?.generated_at ?? null} />
      <TopBar repo={repo} />
      <div className={shell.shell}>
        <SideNav root={`/${repo}`} links={navFor(repo, manifest?.kinds ?? {})} session={authEnabled() ? (viewer?.role ?? null) : null} />
        <main className={shell.main}>{props.children}</main>
      </div>
    </>
  );
}
