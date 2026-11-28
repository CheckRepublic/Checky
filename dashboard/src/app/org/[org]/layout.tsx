import { notFound } from "next/navigation";

import { Footer } from "@/components/Footer";
import { LiveReload } from "@/components/LiveReload";
import { shellMain } from "@/components/shell";
import { TopBar } from "@/components/TopBar";
import { getOrg, listOrgs } from "@/lib/org";

export default async function OrgLayout(props: LayoutProps<"/org/[org]">) {
  const { org } = await props.params;
  const [orgs, rollup] = await Promise.all([listOrgs(), getOrg(org)]);
  // An org of index.json without its rollup file is known but has no data yet: the pages show an empty state.
  if (!orgs.some((entry) => entry.name === org)) notFound();

  return (
    <>
      <LiveReload url={`/api/org/${encodeURIComponent(org)}/stamp`} stamp={rollup?.generated_at || null} />
      <TopBar org={org} />
      <main className={shellMain}>{props.children}</main>
      <Footer org={org} />
    </>
  );
}
