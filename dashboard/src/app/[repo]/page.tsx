import type { Metadata } from "next";

import { RepoOverview } from "@/components/RepoOverview";
import { getManifest } from "@/lib/board";
import { parsePersona } from "@/lib/persona";

export async function generateMetadata(props: PageProps<"/[repo]">): Promise<Metadata> {
  const { repo } = await props.params;
  return { title: (await getManifest(repo))?.display_name ?? repo };
}

export default async function RepoPage(props: PageProps<"/[repo]">) {
  const [{ repo }, searchParams] = await Promise.all([props.params, props.searchParams]);
  return <RepoOverview repo={repo} persona={parsePersona(searchParams.persona)} />;
}
