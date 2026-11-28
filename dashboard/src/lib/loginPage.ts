import { readFileSync } from "node:fs";
import path from "node:path";

// The login page. The proxy lets nothing but /login through before a login (docs/adr/0228), so the page
// carries everything it shows: fonts, Checky's drawings and the favicon are data URIs, style and script
// are inline. The files are read once when the module loads. A missing file costs the font or the
// drawing, never the login itself.

/** What the last post did. Checky shows it: oops, a nap, a confused look. */
export type LoginState = "" | "wrong" | "limit" | "bad";

const MOODS = ["walk", "calm", "shy", "thinking", "oops", "sleepy", "confused"] as const;
type Mood = (typeof MOODS)[number];

function dataUri(file: string, type: string): string {
  try {
    const bytes = readFileSync(path.resolve(/* turbopackIgnore: true */ process.cwd(), file));
    return `data:${type};base64,${bytes.toString("base64")}`;
  } catch {
    return "";
  }
}

const SVG = "image/svg+xml";
const MOOD_SRC = Object.fromEntries(MOODS.map((mood) => [mood, dataUri(`public/checky/a/${mood}.svg`, SVG)])) as Record<Mood, string>;
const ICON = dataUri("public/checky/a/still/calm.svg", SVG);
const FONT_400 = dataUri("src/fonts/ibm-plex-sans-latin-400-normal.woff2", "font/woff2");
const FONT_700 = dataUri("src/fonts/ibm-plex-sans-latin-700-normal.woff2", "font/woff2");

const fontFaces = [
  FONT_400 && `@font-face{font-family:Plex;src:url(${FONT_400}) format("woff2");font-weight:400;font-display:swap}`,
  FONT_700 && `@font-face{font-family:Plex;src:url(${FONT_700}) format("woff2");font-weight:700;font-display:swap}`,
].join("");

/** What Checky says in its bubble, per mood. Decoration: the form says the same for screen readers. */
const SAYS: Record<Mood, string> = {
  walk: "Psst. Password?",
  calm: "Psst. Password?",
  shy: "I'm not looking!",
  thinking: "Checking…",
  oops: "Nope, not that one.",
  sleepy: "Too many tries. Nap time.",
  confused: "Hm? Try again.",
};

// The app's tokens (src/app/globals.css), light and dark.
const TOKENS = `
:root{color-scheme:light dark;--bg:#eef2f7;--panel:#fff;--line:#cbd5e1;--fg:#0f172a;--muted:#475569;
--det:#0369a1;--out:#be123c;--on-det:#fff;--glow:rgba(3,105,161,.14)}
@media (prefers-color-scheme:dark){:root{--bg:#0b1120;--panel:#111a2e;--line:#334155;--fg:#e2e8f0;--muted:#a3b1c6;
--det:#38bdf8;--out:#fb7185;--on-det:#06121f;--glow:rgba(56,189,248,.16)}}`;

const BASE = `
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;min-height:100vh;min-height:100dvh;background:var(--bg);color:var(--fg);font:16px/1.5 Plex,system-ui,-apple-system,"Segoe UI",sans-serif;overflow-x:hidden}
::selection{background:var(--det);color:var(--on-det)}
.form{display:grid;gap:8px}
.form label{font-size:14px;font-weight:700}
.field{position:relative}
.field input{width:100%;height:48px;padding:0 52px 0 14px;border:1px solid var(--line);border-radius:10px;background:var(--bg);color:var(--fg);font:inherit;caret-color:var(--det);transition:border-color .15s,box-shadow .15s}
.field input:hover{border-color:var(--muted)}
.field input:focus{outline:none;border-color:var(--det);box-shadow:0 0 0 4px var(--glow)}
.field input[aria-invalid=true]{border-color:var(--out)}
.peek{position:absolute;top:2px;right:2px;width:44px;height:44px;display:grid;place-items:center;border:0;border-radius:8px;background:none;color:var(--muted);cursor:pointer}
.peek:hover{color:var(--fg)}
.peek:focus-visible,.go:focus-visible{outline:2px solid var(--det);outline-offset:2px}
.peek svg{width:20px;height:20px}.peek .off{display:none}.peek[aria-pressed=true] .on{display:none}.peek[aria-pressed=true] .off{display:block}
.go{margin-top:8px;height:48px;border:0;border-radius:10px;background:var(--det);color:var(--on-det);font:inherit;font-weight:700;cursor:pointer;transition:transform .15s cubic-bezier(.2,.8,.2,1),filter .15s}
.go:hover{filter:brightness(1.08)}.go:active{transform:translateY(1px) scale(.99)}
.go[aria-busy=true]{cursor:progress;filter:saturate(.6)}
.error{margin:4px 0 0;color:var(--out);font-size:14px;font-weight:700}
.walker{position:absolute;left:0;bottom:100%;width:var(--ck);height:var(--ck);margin-bottom:calc(var(--ck) * -.06);pointer-events:none;will-change:transform;z-index:2}
.walker img{display:block;width:100%;height:100%;transition:transform .2s}
.walker.left img{transform:scaleX(-1)}
.bubble{position:absolute;letter-spacing:0;line-height:1.4;left:calc(100% - var(--ck) * .1);bottom:calc(var(--ck) * .62);white-space:nowrap;padding:6px 12px;border:1px solid var(--line);border-radius:14px 14px 14px 4px;background:var(--panel);color:var(--fg);font-size:13px;font-weight:700;box-shadow:0 6px 18px -8px rgba(2,6,23,.45);transition:opacity .2s}
.walker.bl .bubble{left:auto;right:calc(100% - var(--ck) * .1);border-radius:14px 14px 4px 14px}
.bubble:empty{opacity:0}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}`;

// The name as big as the screen allows, Checky walking on top of its letters.
const PAGE_CSS = `
.page{--ck:clamp(72px,11vw,140px);min-height:100vh;min-height:100dvh;display:grid;align-content:center;justify-items:center;gap:40px;padding:120px 16px 64px;position:relative;isolation:isolate;overflow:hidden}
.page::before{content:"";position:absolute;inset:0;z-index:-1;background-image:radial-gradient(var(--line) 1.2px,transparent 1.2px);background-size:28px 28px;-webkit-mask:radial-gradient(70% 60% at 50% 45%,#000,transparent);mask:radial-gradient(70% 60% at 50% 45%,#000,transparent);opacity:.8}
.page::after{content:"";position:absolute;left:50%;top:38%;width:min(900px,120vw);aspect-ratio:2;transform:translate(-50%,-50%);z-index:-1;background:radial-gradient(closest-side,var(--glow),transparent);filter:blur(10px)}
.word{position:relative;margin:0;font-weight:700;font-size:clamp(64px,19vw,232px);line-height:1;letter-spacing:-.05em;text-box:trim-both cap alphabetic}
.word b{color:var(--det)}
.word .track{position:absolute;left:0;right:0;top:0;height:0}
.sub{margin:-12px 0 0;color:var(--muted);font-size:18px;text-align:center;text-wrap:balance}
.row{width:100%;max-width:520px;background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:20px;box-shadow:0 24px 60px -28px rgba(2,6,23,.55)}
.row .form{grid-template-columns:1fr auto;column-gap:10px}
.row .form label{grid-column:1/-1}
.row .go{margin-top:0;padding:0 22px}
.row .error{grid-column:1/-1;order:1}
@media (max-width:480px){.row .form{grid-template-columns:1fr}.row .go{margin-top:8px}.row .error{order:0}}`;

function pageBody(form: string): string {
  return `<div class="page"><main style="display:contents">
<h1 class="word"><span class="sr">checky</span><span aria-hidden="true">CHECK<b>Y</b></span><span class="track" data-track>${WALKER}</span></h1>
<p class="sub">Notes about a codebase, each one traced to a line of code.</p>
<section class="row" aria-label="Log in">${form}</section></main></div>`;
}

const WALKER = `<div class="walker" id="checky" aria-hidden="true"><div class="bubble" id="says"></div><img alt="" src="__MOOD__" draggable="false"></div>`;

const EYE = `<svg class="on" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>`;
const EYE_OFF = `<svg class="off" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.6 5.1A10.4 10.4 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-2.2 3.1M6.6 6.6A17.6 17.6 0 0 0 2 12s3.5 7 10 7a9.7 9.7 0 0 0 5.4-1.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2M2 2l20 20"/></svg>`;

function form(message: string): string {
  const invalid = message ? ` aria-invalid="true" aria-describedby="error"` : "";
  return `<form class="form" method="post" action="/login" id="login">
<label for="password">Password from your invite link</label>
<div class="field"><input id="password" name="password" type="password" autocomplete="current-password" autocorrect="off" autocapitalize="none" spellcheck="false" required autofocus maxlength="200"${invalid}>
<button class="peek" type="button" aria-label="Show password" aria-pressed="false" aria-controls="password">${EYE}${EYE_OFF}</button></div>
${message ? `<p class="error" id="error" role="alert">${message}</p>` : ""}
<button class="go" type="submit">Let me in</button></form>`;
}

/** Walks Checky along its track, and changes its mood with what happens in the form. */
const SCRIPT = (start: Mood, hold: number) => `(() => {
const SRC = ${JSON.stringify(MOOD_SRC)}, SAYS = ${JSON.stringify(SAYS)};
const ck = document.getElementById("checky"), img = ck && ck.querySelector("img"), says = document.getElementById("says");
const track = document.querySelector("[data-track]"), pw = document.getElementById("password");
const peek = document.querySelector(".peek"), form = document.getElementById("login"), go = form && form.querySelector(".go");
if (!ck || !track || !pw) return;
const still = matchMedia("(prefers-reduced-motion: reduce)");
let mood = "", x = -1, dir = 1, until = 0, last = 0, idleUntil = 0, typedAt = 0, busy = false;
const SPEED = 42;
function show(m) {
  if (m === mood) return;
  mood = m;
  if (SRC[m]) img.src = SRC[m];
  says.textContent = m === "walk" ? "" : SAYS[m];
}
// A mood that holds for a while after a failed post. Typing ends it early.
function hold(m, ms) { show(m); until = performance.now() + ms; }
function free() { until = 0; }
function want(now) {
  if (busy) return "thinking";
  if (now < until) return mood;
  if (peek && peek.getAttribute("aria-pressed") === "true" && pw.value) return "shy";
  if (pw.value && now - typedAt < 2600) return "shy";
  if (now < idleUntil) return "calm";
  return "walk";
}
function frame(now) {
  const dt = Math.min(64, now - (last || now)) / 1000;
  last = now;
  const room = Math.max(0, track.clientWidth - ck.offsetWidth);
  if (x < 0) x = room * (${start === "walk" ? "0.15" : "0.5"});
  const m = want(now);
  show(m);
  if (m === "walk" && !still.matches) {
    x += dir * SPEED * dt;
    if (x >= room || x <= 0) {
      x = Math.max(0, Math.min(room, x));
      dir = -dir;
      idleUntil = now + 1400;
    } else if (Math.random() < dt * 0.06) {
      idleUntil = now + 1800;
    }
  } else if (still.matches && mood === "walk") {
    show("calm");
  }
  x = Math.min(x, room);
  ck.style.transform = "translateX(" + x.toFixed(1) + "px)";
  ck.classList.toggle("left", dir < 0);
  ck.classList.toggle("bl", x > room / 2);
  requestAnimationFrame(frame);
}
pw.addEventListener("input", () => { typedAt = performance.now(); free(); });
if (peek) peek.addEventListener("click", () => {
  const on = peek.getAttribute("aria-pressed") !== "true";
  peek.setAttribute("aria-pressed", String(on));
  pw.type = on ? "text" : "password";
  free();
});
if (form) form.addEventListener("submit", () => {
  busy = true;
  if (go) { go.setAttribute("aria-busy", "true"); go.textContent = "Checking…"; }
});
// Back from another page with the browser's back button: the form is fresh again.
addEventListener("pageshow", (e) => { if (e.persisted) { busy = false; if (go) { go.removeAttribute("aria-busy"); go.textContent = "Let me in"; } } });
${hold ? `hold(${JSON.stringify(start)}, ${hold});` : ""}
requestAnimationFrame(frame);
})();`;

const START: Record<LoginState, [Mood, number]> = {
  "": ["walk", 0],
  wrong: ["oops", 3600],
  limit: ["sleepy", 600_000],
  bad: ["confused", 3600],
};

export function loginHtml(message: string, state: LoginState): string {
  const [start, holdMs] = START[state];
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>checky · login</title>${ICON ? `<link rel="icon" href="${ICON}">` : ""}
<style>${fontFaces}${TOKENS}${BASE}${PAGE_CSS}</style></head><body>
${pageBody(form(message)).replace("__MOOD__", MOOD_SRC[start] || MOOD_SRC.walk)}
<script>${SCRIPT(start, holdMs)}</script>
</body></html>`;
}
