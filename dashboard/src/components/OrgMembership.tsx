import { Fragment } from "react";

import { orgHref, orgMapHref } from "@/lib/links";
import { getOrg, orgsOf } from "@/lib/org";
import { neighbours } from "@/lib/orgModel";

import { AppLink } from "./AppLink";

const link = "text-primary no-underline hover:underline";

/**
 * One quiet line per org a repo belongs to: "Part of Acme. Used by: A, B. Uses: C." Each name selects
 * that repository on the org map. Renders nothing for a repo in no org.
 */
export async function OrgMembership({ repo }: { repo: string }) {
  const orgs = await orgsOf(repo);
  if (orgs.length === 0) return null;
  const rollups = await Promise.all(orgs.map((org) => getOrg(org.name)));

  return (
    <div className="flex flex-col gap-0.5 text-[13px] text-muted-foreground">
      {orgs.map((org, index) => {
        const rollup = rollups[index];
        const titleOf = new Map((rollup?.repos ?? []).map((member) => [member.name, member.display_name]));
        const around = rollup ? neighbours(rollup.graph.edges, repo) : null;
        const names = (repos: readonly string[]) =>
          repos.length === 0
            ? "none"
            : repos.map((name, position) => (
                <Fragment key={name}>
                  {position > 0 ? ", " : null}
                  <AppLink href={orgMapHref(org.name, { repo: name })} className={link}>
                    {titleOf.get(name) ?? name}
                  </AppLink>
                </Fragment>
              ));
        return (
          <p key={org.name}>
            Part of{" "}
            <AppLink href={orgHref(org.name)} className={link}>
              {org.display_name}
            </AppLink>
            .
            {around ? (
              <>
                {" "}
                Used by: {names(around.usedBy)}. Uses: {names(around.uses)}.{" "}
                <AppLink href={orgMapHref(org.name, { repo })} className={link}>
                  Show on the map
                </AppLink>
              </>
            ) : null}
          </p>
        );
      })}
    </div>
  );
}
