import { authEnabled, clearedCookie, revoke, tokenFromCookieHeader, verifyToken } from "@/lib/auth";

// Logout: the token is marked as logged out on the server, so a copy of it stops working too,
// and the cookie is cleared. POST only, from the button in the side bar.
export async function POST(request: Request) {
  if (!authEnabled()) return new Response(null, { status: 303, headers: { location: "/" } });
  // A form of another site must not log a visitor out.
  const origin = request.headers.get("origin");
  const host = request.headers.get("x-forwarded-host") ?? request.headers.get("host");
  if (origin && host && new URL(origin).host !== host) return new Response("Wrong origin.", { status: 403 });
  const viewer = verifyToken(tokenFromCookieHeader(request.headers.get("cookie")));
  if (viewer) revoke(viewer);
  return new Response(null, { status: 303, headers: { location: "/login", "set-cookie": clearedCookie(), "cache-control": "no-store" } });
}
