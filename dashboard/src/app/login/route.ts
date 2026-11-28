import { authEnabled, issueToken, roleForPassword, sessionCookie, verifyToken, SESSION_COOKIE } from "@/lib/auth";
import { clientIp, hit, over } from "@/lib/rateLimit";

// The login page: plain HTML with its style inline, so it needs nothing that sits behind the login.
// A right password gives a session token for its role (24 hours) in an HttpOnly cookie.

/**
 * Failed logins per address and in all, within two minutes. A venue shares one address, so only failures count,
 * and the window is short: a wrong password from one person locks the room out for two minutes at most.
 * nginx limits all login posts to 20 per minute and address.
 */
const FAILS_PER_IP = 30;
const FAILS_ALL = 300;
const WINDOW_MS = 2 * 60 * 1000;

const page = (message: string, status = 200) =>
  new Response(
    `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>checky · login</title>
<style>
:root{color-scheme:light dark;--bg:#f6f7f9;--card:#fff;--ink:#14171c;--muted:#5b6472;--line:#d8dde5;--accent:#2563eb;--bad:#b42318}
@media (prefers-color-scheme:dark){:root{--bg:#0d1117;--card:#151b23;--ink:#e6edf3;--muted:#9aa4b2;--line:#2b3440;--accent:#5b9dff;--bad:#ff8a80}}
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif;padding:16px}
main{width:100%;max-width:360px;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:28px}
h1{margin:0 0 4px;font-size:22px}p{margin:0 0 20px;color:var(--muted);font-size:14px}
label{display:block;font-size:14px;margin-bottom:6px}input{width:100%;padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:transparent;color:inherit;font:inherit}
button{margin-top:16px;width:100%;padding:10px;border:0;border-radius:8px;background:var(--accent);color:#fff;font:inherit;font-weight:600;cursor:pointer}
.error{color:var(--bad);margin:12px 0 0;font-size:14px}
</style></head><body><main>
<h1>checky</h1><p>Enter the password you got with the link.</p>
<form method="post" action="/login"><label for="password">Password</label>
<input id="password" name="password" type="password" autocomplete="current-password" required autofocus maxlength="200">
<button type="submit">Log in</button></form>${message ? `<p class="error" role="alert">${message}</p>` : ""}
</main></body></html>`,
    { status, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store", "x-frame-options": "DENY" } },
  );

export async function GET(request: Request) {
  if (!authEnabled()) return Response.redirect(new URL("/", request.url), 303);
  // Already logged in: go to the dashboard.
  const cookie = request.headers.get("cookie") ?? "";
  const token = cookie.split(";").map((part) => part.trim()).find((part) => part.startsWith(`${SESSION_COOKIE}=`))?.slice(SESSION_COOKIE.length + 1);
  if (verifyToken(token)) return new Response(null, { status: 303, headers: { location: "/" } });
  return page("");
}

export async function POST(request: Request) {
  if (!authEnabled()) return new Response(null, { status: 303, headers: { location: "/" } });
  const ip = clientIp(request.headers);
  if (over(`loginfail:${ip}`, FAILS_PER_IP, WINDOW_MS) || over("loginfail:all", FAILS_ALL, WINDOW_MS)) {
    return page("Too many wrong passwords. Wait a few minutes.", 429);
  }
  let password = "";
  try {
    const form = await request.formData();
    const value = form.get("password");
    password = typeof value === "string" ? value : "";
  } catch {
    return page("The form could not be read.", 400);
  }
  const role = roleForPassword(password);
  if (!role) {
    hit(`loginfail:${ip}`, FAILS_PER_IP, WINDOW_MS);
    hit("loginfail:all", FAILS_ALL, WINDOW_MS);
    return page("Wrong password.", 401);
  }
  const { token } = issueToken(role);
  return new Response(null, { status: 303, headers: { location: "/", "set-cookie": sessionCookie(token), "cache-control": "no-store" } });
}
