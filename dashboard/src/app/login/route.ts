import { authEnabled, checkPassword, issueToken, sessionCookie, verifyToken, SESSION_COOKIE } from "@/lib/auth";
import { loginHtml, type LoginState } from "@/lib/loginPage";
import { clientIp, hit, over } from "@/lib/rateLimit";

// The login page: plain HTML that carries its style, fonts and drawings (src/lib/loginPage.ts), so it
// needs nothing that sits behind the login.
// A right password gives a session token for its role (24 hours) in an HttpOnly cookie.

/**
 * Failed logins per address and in all, within two minutes. A venue shares one address, so only failures count,
 * and the window is short: a wrong password from one person locks the room out for two minutes at most.
 * nginx limits all login posts to 20 per minute and address.
 */
const FAILS_PER_IP = 30;
const FAILS_ALL = 300;
const WINDOW_MS = 2 * 60 * 1000;

const page = (message: string, status = 200, state: LoginState = "") =>
  new Response(loginHtml(message, state), {
    status,
    headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store", "x-frame-options": "DENY" },
  });

export async function GET(request: Request) {
  // Without CHECKY_AUTH=on nothing needs a login, but the page is still shown so it can be worked on
  // locally. Its form post just goes to the dashboard then.
  if (!authEnabled()) return page("");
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
    return page("Too many wrong passwords. Wait a few minutes.", 429, "limit");
  }
  let password = "";
  try {
    const form = await request.formData();
    const value = form.get("password");
    password = typeof value === "string" ? value : "";
  } catch {
    return page("The form could not be read.", 400, "bad");
  }
  const role = await checkPassword(password);
  if (role === "busy") return page("Too many logins at the same moment. Try again in a few seconds.", 429, "limit");
  if (!role) {
    hit(`loginfail:${ip}`, FAILS_PER_IP, WINDOW_MS);
    hit("loginfail:all", FAILS_ALL, WINDOW_MS);
    return page("Wrong password.", 401, "wrong");
  }
  const { token } = issueToken(role);
  return new Response(null, { status: 303, headers: { location: "/", "set-cookie": sessionCookie(token), "cache-control": "no-store" } });
}
