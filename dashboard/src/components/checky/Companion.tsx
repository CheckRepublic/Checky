"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";

import { askQuestion } from "@/app/[repo]/ask/actions";
import { PAGE_LINES, matchView, viewOf } from "@/lib/checkyGuide";
import { MARK_BOARD, MARK_MODEL } from "@/lib/checkyLines";
import type { CheckyInfo } from "@/lib/checkyTypes";
import { PERSONA_PARAM, parsePersona, withPersona } from "@/lib/persona";

import { BUBBLE_ID, CheckyBubble } from "./CheckyBubble";
import "./companion.css";
import type { BubbleChip, BubbleScene, CheckyPage } from "./types";
import { useCheckyDrag } from "./useCheckyDrag";
import { useCheckyLife } from "./useCheckyLife";
import { useCheckyTour } from "./useCheckyTour";

import { GREETED_KEY, NO_ANSWER, shown, redirectTarget, firstOfSession, createStage } from "./stage";

interface SmallLine {
  text: string;
  mark?: string;
  count: number;
}

interface FullBubble {
  count: number;
  scene?: BubbleScene;
  focus: boolean;
  line: string;
  mark?: string;
  placeholder: string;
  /** "Graph" and "Code" as far as the page has them, as tabs or as sections. */
  tabs: string[];
  /** The page shows the navigation, so the tour can start from it (a missing page has none). */
  nav: boolean;
}

interface AskRun {
  line: string;
  longLine: string;
  startedAt: number;
}

const TAB_CHIPS = ["Graph", "Code"] as const;
/** A mouse click on him waits this long for a second one: a double click pets him and opens nothing. */
const PET_WAIT_MS = 200;

/** The tab of the page whose name starts with `name` (a count may follow the name). */
function findTab(name: string): HTMLElement | null {
  const wanted = name.toLowerCase();
  return (
    Array.from(document.querySelectorAll<HTMLElement>('[role="tab"]')).find(
      (tab) => shown(tab) && (tab.textContent ?? "").trim().toLowerCase().startsWith(wanted),
    ) ?? null
  );
}

/** The finding page shows the graph and the code as sections of one page (#overview and #code), no longer as tabs. */
const SECTION_OF: Record<(typeof TAB_CHIPS)[number], string> = { Graph: "overview", Code: "code" };

/** The section of the finding page for a chip, or null. A missing graph or code is a short note with the same id, not a section. */
function findSection(name: (typeof TAB_CHIPS)[number]): HTMLElement | null {
  const element = document.getElementById(SECTION_OF[name]);
  return element instanceof HTMLElement && element.tagName === "SECTION" && shown(element) ? element : null;
}

function shortLabel(text: string): string {
  return text.length > 48 ? `${text.slice(0, 47).trimEnd()}…` : text;
}

const never = () => () => {};

interface CompanionProps {
  /** The repositories of the export, for the chips of the start page. */
  repos: readonly { name: string; displayName: string }[];
}

/**
 * Checky, the companion: one Checky for the whole dashboard, drawn over the page. He stands in the
 * place a page offers him, walks when the page changes, leads to controls and answers questions.
 */
export function Companion({ repos }: CompanionProps) {
  const pathname = usePathname();
  // He needs the window, so the server and the first render of the browser draw nothing.
  const inBrowser = useSyncExternalStore(
    never,
    () => true,
    () => false,
  );
  // The login page has its own Checky, walking on the letters.
  if (!inBrowser || pathname === "/login") return null;
  return <CheckyOnStage repos={repos} />;
}

function CheckyOnStage({ repos }: CompanionProps) {
  const pathname = usePathname();
  const search = useSearchParams();
  const router = useRouter();
  const persona = parsePersona(search.get(PERSONA_PARAM));
  const answer = search.get("answer");
  const routeKey = `${pathname}?${answer ?? ""}`;

  const [stage] = useState(createStage);
  const [sessionFirst] = useState(firstOfSession);
  const [route, setRoute] = useState({ key: routeKey, visit: 0, led: false });
  const [ledNext, setLedNext] = useState(false);
  const [small, setSmall] = useState<SmallLine | null>(null);
  const [full, setFull] = useState<FullBubble | null>(null);
  const [live, setLive] = useState("");
  const [loaded, setLoaded] = useState<CheckyInfo | null>(null);
  const [text, setText] = useState("");
  const [ask, setAsk] = useState<AskRun | null>(null);
  const [seconds, setSeconds] = useState(0);
  const [failure, setFailure] = useState<{ line: string; error: string } | null>(null);
  const [busyLine, setBusyLine] = useState<string | null>(null);
  const figureRef = useRef<HTMLDivElement>(null);
  const openTimer = useRef(0);
  // The small and the full bubble are never shown together, so one ref holds the open one.
  const bubbleRef = useRef<HTMLDivElement>(null);
  // The field of the top bar when it opened the bubble: Escape gives the focus back to it, not to Checky.
  const openerRef = useRef<HTMLElement | null>(null);

  // A page arrived: count it, and close what he said on the last one.
  if (route.key !== routeKey) {
    setRoute({ key: routeKey, visit: route.visit + 1, led: ledNext });
    setLedNext(false);
    setSmall(null);
    setFull(null);
    setFailure(null);
  }

  const { repo, view } = useMemo(() => viewOf(pathname), [pathname]);
  const page = useMemo<CheckyPage>(
    () => ({ pathname, repo, view, visit: route.visit, first: sessionFirst && route.visit === 0, led: route.led }),
    [pathname, repo, view, route.visit, route.led, sessionFirst],
  );
  const info = repo !== null && loaded?.repo === repo ? loaded : null;
  const name = info?.displayName ?? repos.find((entry) => entry.name === repo)?.displayName ?? repo ?? "";
  const running = ask !== null;
  const open = full !== null;
  const { api } = stage;

  const openFull = (scene: BubbleScene | undefined, focus: boolean) => {
    let line = scene?.text ?? "";
    if (!scene) {
      if (info && !info.canAsk) line = stage.pick("noRight");
      else if (view === "start") line = stage.pick("start");
      else if (api.placeMood() === "confused") line = stage.pick("missing");
      // A repository without a briefing shows its overview there: the line about the briefing would be wrong.
      else if (view === "briefing" && info?.briefing === false) line = stage.pick("open");
      else line = PAGE_LINES[view] || stage.pick("open");
    }
    setSmall(null);
    setFull({
      count: stage.count(),
      scene,
      focus,
      line,
      mark: scene?.mark,
      placeholder: stage.pick("open"),
      tabs: view === "finding" ? TAB_CHIPS.filter((tab) => findTab(tab) !== null || findSection(tab) !== null) : [],
      nav: Array.from(document.querySelectorAll("[data-checky-nav]")).some(shown),
    });
    setLive(scene?.mark ? `${line} ${scene.mark}` : line);
  };

  const closeFull = () => {
    setFull(null);
    setFailure(null);
    setBusyLine(null);
    // The next bubble may open by itself (a tour stop): Escape there gives the focus to Checky.
    openerRef.current = null;
  };

  const showLine = (line: string, mark: string | undefined, count: number) => {
    setLive(mark ? `${line} ${mark}` : line);
    // With the full bubble open the line is said there. A scene (a stop of the tour) keeps its own text.
    if (api.bubbleOpen()) setFull((current) => (current && !current.scene ? { ...current, line, mark } : current));
    else setSmall({ text: line, mark, count });
  };

  useLayoutEffect(() => {
    stage.mount(figureRef.current);
    return () => stage.mount(null);
  }, [stage]);

  // Every render hands the stage what it needs, before the effect below tells it about a new page.
  useLayoutEffect(() => {
    stage.setBubble(bubbleRef.current);
    stage.sync({
      page,
      info,
      asking: running,
      answer: answer !== null,
      facts: { repo: name || undefined, repos: repos.length, stops: info?.tour.length },
      showLine,
      hideLine: () => setSmall(null),
      openFull,
      closeFull,
      markLed: () => setLedNext(true),
    });
  });

  // A layout effect, so his walk has started before the effects of the parts ask whether he has settled.
  useLayoutEffect(() => {
    stage.routeChanged();
  }, [stage, page]);

  const life = useCheckyLife(api, page);
  const drag = useCheckyDrag(api);
  const tour = useCheckyTour(api, page);

  // The greeting is said on the first page of a browser session only.
  useEffect(() => {
    try {
      window.sessionStorage.setItem(GREETED_KEY, "1");
    } catch {
      // no storage: he greets on every load
    }
  }, []);

  // The facts for his chips.
  useEffect(() => {
    if (repo === null) return;
    let wanted = true;
    fetch(`/api/${encodeURIComponent(repo)}/checky?${PERSONA_PARAM}=${persona}`)
      .then((response) => (response.ok ? (response.json() as Promise<CheckyInfo>) : null))
      .then((data) => {
        if (wanted) setLoaded(data);
      })
      // A failed fetch is "no info": he still stands, walks and leads.
      .catch(() => {
        if (wanted) setLoaded(null);
      });
    return () => {
      wanted = false;
    };
  }, [repo, persona]);

  const startedAt = ask?.startedAt;
  useEffect(() => {
    if (startedAt === undefined) return;
    const timer = window.setInterval(() => setSeconds(Math.round((Date.now() - startedAt) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [startedAt]);

  // Clicks he takes over: the "Ask Checky" field of the top bar opens his bubble, and he leads a click
  // on a control with data-checky-go. In the capture phase of the window, so it runs before the link.
  useEffect(() => {
    const onClick = (event: MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const control = event.target instanceof Element ? event.target.closest<HTMLElement>("[data-checky-go], [data-checky-ask]") : null;
      if (!control || !stage.ready()) return;
      if (control.hasAttribute("data-checky-ask")) {
        // Without his data the bubble has no question field: then the field stays the link to the Ask page.
        if (!info) return;
        event.preventDefault();
        event.stopPropagation();
        openerRef.current = control;
        api.openBubble(undefined, { focus: true });
        return;
      }
      if (!stage.leads(control)) return;
      // The click is held: he presses the control, then its real click goes through once.
      event.preventDefault();
      event.stopPropagation();
      stage.lead(control);
    };
    window.addEventListener("click", onClick, true);
    return () => window.removeEventListener("click", onClick, true);
  }, [stage, api, info]);

  // The full bubble closes on Escape and on a click outside.
  useEffect(() => {
    if (!open) return;
    const onDown = (event: PointerEvent) => {
      const target = event.target;
      // A click on the field of the top bar opens the bubble again at once: closing first would only flicker.
      if (target instanceof Element && target.closest(".checky-figure, [data-checky-ask]")) return;
      api.closeBubble();
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      const inside = document.activeElement?.closest(".checky-figure") != null;
      const opener = openerRef.current;
      api.closeBubble();
      if (inside) (opener?.isConnected ? opener : api.element())?.focus({ preventScroll: true });
    };
    document.addEventListener("pointerdown", onDown, true);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown, true);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, api]);

  const lineShown = full?.scene ? full.line : ask ? (busyLine ?? (seconds >= 12 ? ask.longLine : ask.line)) : failure ? failure.line : (full?.line ?? "");

  // The size of a bubble changes with its text, so it is placed again. Not on every render: a bubble
  // that the user scrolled along with must not jump while he types.
  useLayoutEffect(() => {
    stage.placeBubble();
  }, [stage, small?.count, full?.count, lineShown, failure, info]);

  /** He says where the answer is when the redirect to it never reached this window. */
  const offerAnswer = (href: string) => {
    api.openBubble({
      text: stage.pick("answerReady"),
      mark: MARK_MODEL,
      field: false,
      chips: [
        {
          id: "answer",
          label: "Show the answer",
          run: () => {
            api.closeBubble();
            stage.arriveWith(MARK_MODEL, true);
            router.push(href);
          },
        },
      ],
    });
  };

  const sendQuestion = (question: string) => {
    if (repo === null) return;
    // A scene with a field (the end of the tour) keeps its own text. From a question on the bubble is
    // the usual one, so it shows the asking line, the seconds and a failure.
    setFull((current) => (current?.scene ? { ...current, scene: undefined, mark: undefined } : current));
    if (ask) {
      const line = stage.pick("busy");
      setBusyLine(line);
      setLive(line);
      window.setTimeout(() => setBusyLine(null), 2500);
      return;
    }
    const run: AskRun = { line: stage.pick("asking"), longLine: stage.pick("askingLong"), startedAt: stage.now() };
    const startedVisit = route.visit;
    setAsk(run);
    setSeconds(0);
    setFailure(null);
    setLive(run.line);
    const form = new FormData();
    form.set("question", question);
    form.set("persona", persona);
    // Not inside a transition of this component: React would hold every navigation back until the
    // answer is there (seen in the browser), and the user is free to read on while Checky thinks.
    // Next starts its own transition for the call, so the redirect to the answer still works.
    void (async () => {
      let error: string | null = null;
      let href: string | null = null;
      try {
        // The action comes back only when it failed: on success it redirects, and Next rejects the call.
        error = (await askQuestion(repo, NO_ANSWER, form)).error ?? "The command returned no answer.";
      } catch (thrown) {
        href = redirectTarget(thrown);
        // The connection can break after the server took the question, so he does not say "ask again".
        if (!href) error = "I could not confirm that the question arrived. Look at all questions before you ask again.";
      }
      setAsk(null);
      if (href) {
        const to = href;
        setText("");
        // The page of the answer comes next: closed now, the bubble never shows the line of the old page in between.
        api.closeBubble();
        stage.answerComes(to, startedVisit, () => offerAnswer(to));
        return;
      }
      const line = stage.pick("failed");
      setFailure({ line, error: error ?? "" });
      api.setMood("oops", { once: true });
      if (!api.bubbleOpen()) api.openBubble();
      // After the bubble opened: its page line must not take the word from the failure.
      setLive(`${line} ${error ?? ""}`);
    })();
  };

  const submit = () => {
    const typed = text.trim();
    if (!typed) return;
    const items = Array.from(document.querySelectorAll<HTMLElement>("[data-checky-nav]"))
      .filter(shown)
      .map((element) => ({ id: element.dataset.checkyNav ?? "", label: element.textContent ?? "", element }));
    const item = matchView(typed, items);
    if (!item) {
      sendQuestion(typed);
      return;
    }
    // A view name: he says a lead line on the way and presses its navigation item.
    setText("");
    api.closeBubble();
    void api.press(item.element);
  };

  /** A chip of the usual bubble: the bubble closes, then he acts. */
  const chip = (id: string, label: string, run: () => void, title?: string): BubbleChip => ({
    id,
    label,
    title,
    run: () => {
      api.closeBubble();
      run();
    },
  });

  const usualChips = (): BubbleChip[] => {
    const chips: BubbleChip[] = [];
    if (view === "start") {
      for (const entry of repos) {
        chips.push(
          chip(`repo-${entry.name}`, entry.displayName, () => {
            const links = Array.from(document.querySelectorAll<HTMLElement>(`main a[href="/${CSS.escape(entry.name)}"], main a[href^="/${CSS.escape(entry.name)}?"]`)).filter(shown);
            // Other links of the start page lead to the repository too; its card is the one with a heading.
            const card = links.find((link) => link.querySelector("h3") !== null) ?? links[0];
            if (card) void api.press(card);
          }),
        );
      }
      return chips;
    }
    if (repo === null || !info) return chips;
    const fixFirst = info.fixFirst;
    if (view === "briefing" && fixFirst) {
      chips.push(
        chip(
          "show",
          "Show me",
          () => {
            const go = Array.from(document.querySelectorAll<HTMLElement>("main [data-checky-go]")).find(shown);
            if (go) {
              stage.lead(go);
              return;
            }
            // The page names no control for it: he hops on "Findings" and the finding opens.
            const item = document.querySelector<HTMLElement>('[data-checky-nav="findings"]');
            stage.arriveWith(MARK_BOARD, false);
            const act = () => router.push(withPersona(fixFirst.href, persona));
            if (item && shown(item)) void stage.press(item, { act });
            else act();
          },
          fixFirst.title,
        ),
      );
    }
    for (const tab of full?.tabs ?? []) {
      chips.push(
        chip(`tab-${tab}`, tab, () => {
          const element = findTab(tab);
          if (element) {
            void api.press(element);
            return;
          }
          // A section: he walks into its top right corner while the page scrolls to it, and points.
          const section = findSection(tab as (typeof TAB_CHIPS)[number]);
          if (!section) return;
          section.scrollIntoView({ block: "start", behavior: api.still() ? "auto" : "smooth" });
          void api.walkTo(section, { corner: true }).then(() => api.sayMoment("arrive", { mark: MARK_BOARD }));
        }),
      );
    }
    for (const saved of info.saved.slice(0, 3)) {
      chips.push(
        chip(
          `saved-${saved.answerId}`,
          shortLabel(saved.text),
          () => {
            const href = withPersona(`/${repo}/ask?answer=${encodeURIComponent(saved.answerId)}`, persona);
            // The answer is open already: he only walks to it.
            if (view === "ask" && answer === saved.answerId) stage.answerComes(href, route.visit, () => {});
            else {
              stage.arriveWith(MARK_MODEL, true);
              router.push(href);
            }
          },
          saved.text,
        ),
      );
    }
    if (info.tour.length > 0 && full?.nav) chips.push(chip("tour", "Show me around", tour.start));
    // The field of the top bar opens his bubble, so this chip is the way to the Ask page with every question.
    if (view !== "ask") chips.push(chip("questions", "All questions", () => router.push(withPersona(`/${repo}/ask`, persona))));
    return chips;
  };

  const withField = full !== null && full.scene?.field !== false && repo !== null && info?.canAsk === true;

  return (
    <div className="checky-layer">
      <div ref={figureRef} className="checky-figure">
        <button
          type="button"
          className="checky-btn"
          aria-label={name ? `Checky. Ask me about ${name}` : "Checky"}
          aria-expanded={open}
          aria-controls={open ? BUBBLE_ID : undefined}
          onClick={(event) => {
            if (drag.wasDrag()) return;
            openerRef.current = null;
            window.clearTimeout(openTimer.current);
            const show = () => api.openBubble(undefined, { focus: true });
            if (open) api.closeBubble();
            // A key (detail 0) and a finger open at once. A mouse click waits for a second one, so
            // petting him does not flash the bubble; the second click of a double click opens nothing.
            else if (event.detail === 0 || (event.nativeEvent as PointerEvent).pointerType === "touch") show();
            else if (event.detail === 1) openTimer.current = window.setTimeout(show, PET_WAIT_MS);
          }}
          // A line he just said (after a drop, on arrival) keeps the word: no "Hm?" over it.
          onPointerEnter={small ? undefined : life.onPointerEnter}
          onDoubleClick={life.onDoubleClick}
          onPointerDown={(event) => {
            // The second press of a double click: the bubble of the first click must not open under it.
            window.clearTimeout(openTimer.current);
            drag.onPointerDown(event);
          }}
        >
          <span className="checky-body">
            <span className="checky-face">
              {/* Two layers of the drawing; the stage sets their src. A plain img, as in Mascot. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img className="checky-img" alt="" draggable={false} />
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img className="checky-img" alt="" draggable={false} />
            </span>
          </span>
          {running && !open ? <span className="checky-badge">{seconds} s</span> : null}
        </button>
        {small && !open ? (
          <div key={small.count} ref={bubbleRef} className="checky-bubble checky-say">
            {small.text}
            {small.mark ? <span className="mt-0.5 block text-xs font-normal text-muted-foreground">{small.mark}</span> : null}
          </div>
        ) : null}
        {full ? (
          <CheckyBubble
            key={full.count}
            bubbleRef={bubbleRef}
            line={lineShown}
            seconds={!full.scene && ask ? seconds : null}
            error={!full.scene && !ask ? failure?.error : null}
            mark={full.scene || (!ask && !failure) ? full.mark : undefined}
            chips={full.scene ? full.scene.chips : usualChips()}
            field={
              withField
                ? {
                    value: text,
                    placeholder: full.placeholder,
                    label: `Ask Checky about ${name}`,
                    onChange: (value) => {
                      setText(value);
                      setFailure(null);
                    },
                    onSubmit: submit,
                  }
                : null
            }
            focus={full.focus}
          />
        ) : null}
      </div>
      <div className="sr-only" aria-live="polite">
        {live}
      </div>
    </div>
  );
}
