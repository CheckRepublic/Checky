import "server-only";

import { cookies } from "next/headers";

import { OPEN_VIEWER, SESSION_COOKIE, authEnabled, ownedBy, verifyToken, type Role, type Viewer } from "./auth";

/** The viewer of this request, checked again from the cookie. null when login is on and the token is not valid. */
export async function currentViewer(): Promise<Viewer | null> {
  if (!authEnabled()) return OPEN_VIEWER;
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  return verifyToken(token);
}

export function canAsk(role: Role | undefined): boolean {
  return role === "ask" || role === "admin";
}

// Who may give a verdict is a rule about roles only, so it lives next to the roles and a test can load it.
export { canReview } from "./auth";

/**
 * Typed questions and their answers are shown to the login that asked them and to admins.
 * Saved questions (from the repo file or marked by an admin) are shown to everyone.
 */
export function questionVisible(viewer: Viewer | null, id: string, saved: boolean, owner = ""): boolean {
  if (saved) return true;
  if (!viewer) return false;
  if (viewer.role === "admin") return true;
  // The owner is stored with the question, so a question whose answer timed out stays visible to its login.
  return (owner !== "" && owner === viewer.sub) || ownedBy(id, viewer.sub);
}
