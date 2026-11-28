import { notFound } from "next/navigation";

import { Footer } from "@/components/Footer";
import { LiveReload } from "@/components/LiveReload";
import { shellMain } from "@/components/shell";
import { TopBar } from "@/components/TopBar";
import { getManifest, listRepos } from "@/lib/board";

export default async function RepoLayout(props: LayoutProps<"/[repo]">) {
  const { repo } = await props.params;
  const [repos, manifest] = await Promise.all([listRepos(), getManifest(repo)]);
  // A repo from index.json without a manifest is known but has no data yet: the pages show an empty state.
  if (!manifest && !repos.some((entry) => entry.name === repo)) notFound();

  return (
    <>
      <LiveReload url={`/api/${encodeURIComponent(repo)}/stamp`} stamp={manifest?.generated_at ?? null} />
      <TopBar repo={repo} />
      <main className={shellMain}>{props.children}</main>
      <Footer repo={repo} />
    </>
  );
}
