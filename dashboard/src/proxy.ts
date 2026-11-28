import { NextResponse, type NextRequest } from "next/server";

import { SESSION_COOKIE, authEnabled, verifyToken } from "@/lib/auth";
import { hit } from "@/lib/rateLimit";

// The gate in front of every request when CHECKY_AUTH=on (docs/adr/0228). Without a valid session
// token nothing is served: no page, no script, no image, no API answer, no server action. Only the
// login page and its form post pass. Pages and actions check the token again themselves.

/** Requests per login and minute. A page with its prefetches and chunks is a few dozen. */
const REQUESTS_PER_MINUTE = Number(process.env.CHECKY_REQUESTS_PER_MINUTE ?? 1200);

export function proxy(request: NextRequest) {
  if (!authEnabled()) return NextResponse.next();
  const { pathname } = request.nextUrl;
  if (pathname === "/login") return NextResponse.next();

  const viewer = verifyToken(request.cookies.get(SESSION_COOKIE)?.value);
  if (!viewer) {
    const wantsPage = request.method === "GET" && (request.headers.get("accept") ?? "").includes("text/html") && !request.headers.has("rsc");
    // The public host from nginx: behind two proxies request.url names the inner one.
    if (wantsPage) {
      const host = request.headers.get("x-forwarded-host") ?? request.headers.get("host") ?? request.nextUrl.host;
      const proto = request.headers.get("x-forwarded-proto") ?? request.nextUrl.protocol.replace(":", "");
      return NextResponse.redirect(`${proto}://${host}/login`, 303);
    }
    return new NextResponse("Login required.", { status: 401, headers: { "cache-control": "no-store", "content-type": "text/plain" } });
  }
  const wait = hit(`req:${viewer.sub}`, REQUESTS_PER_MINUTE, 60_000);
  if (wait > 0) {
    return new NextResponse("Too many requests.", { status: 429, headers: { "retry-after": String(Math.ceil(wait / 1000)), "cache-control": "no-store" } });
  }
  const response = NextResponse.next();
  response.headers.set("cache-control", "private, no-store");
  return response;
}

// Every path. No exception for _next/static, images or public files: they are behind the login too.
export const config = { matcher: "/:path*" };
