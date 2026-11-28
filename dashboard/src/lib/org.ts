import "server-only";

import { readResultsJson, safe } from "./board";
import { normaliseOrg, normaliseOrgRefs, orgsContaining } from "./orgModel";
import type { OrgExport, OrgRef } from "./types";

// The org level of the export: the "orgs" list of index.json and one rollup file per org in
// results/_orgs/. Read through the file cache of board.ts, so a new export shows up the same way.

/** Folder of the rollups. Its leading underscore keeps it apart from the repo folders, whose names start with a letter or digit. */
const ORGS_DIR = "_orgs";

/** Every org of index.json, with its member repos. [] for an export without orgs. */
export async function listOrgs(): Promise<OrgRef[]> {
  return normaliseOrgRefs(await readResultsJson("index.json")).filter((org) => safe(org.name));
}

/** The rollup of one org, or null when the name is not safe, the org is not listed, or its file is missing. */
export async function getOrg(org: string): Promise<OrgExport | null> {
  if (!safe(org)) return null;
  const [orgs, raw] = await Promise.all([listOrgs(), readResultsJson(ORGS_DIR, `${org}.json`)]);
  const ref = orgs.find((entry) => entry.name === org);
  if (!ref) return null;
  const rollup = normaliseOrg(raw, org);
  if (!rollup) return null;
  // index.json is written with the rollups and holds the display name the switcher shows; the two agree, but the index wins if not.
  return { ...rollup, display_name: ref.display_name || rollup.display_name, github: rollup.github ?? ref.github };
}

/** The orgs a repo is a member of. Usually none or one. */
export async function orgsOf(repo: string): Promise<OrgRef[]> {
  return orgsContaining(await listOrgs(), repo);
}
