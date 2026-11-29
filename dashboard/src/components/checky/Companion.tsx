"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useEffectEvent, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";

import type { CheckyReply } from "@/app/[repo]/ask/checkyActions";
import { describeBox, matchBox } from "@/lib/checkyBoxes";
import { PAGE_LINES, matchView, viewOf } from "@/lib/checkyGuide";
import { WAIT_MS } from "@/lib/checkyExplainClient";
import { ABOUT_ASK, ABOUT_QUESTIONS, MARK_BOARD, MARK_WRITTEN } from "@/lib/checkyLines";
import type { CheckyInfo } from "@/lib/checkyTypes";
import { PERSONA_PARAM, parsePersona, withPersona } from "@/lib/persona";

import { CheckyBoard } from "./CheckyBoard";
import { BUBBLE_ID, CheckyBubble } from "./CheckyBubble";
import "./companion.css";
import { askLine } from "./explainBox";
import type { BubbleChip, BubbleScene, CheckyApi, CheckyPage } from "./types";
import { useCheckyChat, type ChatAbout, type ChatMessage } from "./useCheckyChat";
import { useCheckyDrag } from "./useCheckyDrag";
import { useCheckyLife } from "./useCheckyLife";
import { useCheckyNotice } from "./useCheckyNotice";
import { useCheckyTour } from "./useCheckyTour";

import { GREETED_KEY, PHONE_WIDTH, shown, firstOfSession, createStage } from "./stage";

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

const TAB_CHIPS = ["Graph", "Code"] as const;
/** A mouse click on him waits this long for a second one: a double click pets him and opens nothing. */
const PET_WAIT_MS = 200;
/** After a drop on a box he looks at it this long before he says what it shows. */
const CHECK_MS = 1000;
/** The name of his button while his "!" shows: he noticed a box and waits for a click. */
const HINT_LABEL = "Checky wants to show you something";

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

/** On a phone the board is a sheet from below, and his bubble would lie over its top. */
const sheet = () => window.innerWidth < PHONE_WIDTH;

type SpotOwner = "about" | "mention";

/**
 * Who put the spotlight where it is: a drop on a box ("about") or a reply that names a box ("mention").
 * Each clears only its own, so closing the board leaves the box of a drop lit.
 */
function createSpot(api: CheckyApi) {
  let owner: SpotOwner | null = null;
  return {
    /** Marks the spotlight as coming, so an older owner no longer clears it. */
    claim(by: SpotOwner) {
      owner = by;
    },
    /** Lights the box, unless another owner took over meanwhile. `force` takes it over. */
    show(by: SpotOwner, box: HTMLElement, force = false) {
      if (!force && owner !== by) return;
      owner = by;
      api.spotlight(box);
    },
    /** Clears the spotlight when it is this owner's. Returns whether it was. */
    clear(by: SpotOwner): boolean {
      if (owner !== by) return false;
      owner = null;
      api.spotlight(null);
      return true;
    },
    /** The tour lights its own boxes: what is lit then is no owner's, so closing the board leaves it. */
    release() {
      owner = null;
    },
  };
}

interface CompanionProps {
  /** The repositories of the export, for the chips of the start page. */
  repos: readonly { name: string; displayName: string }[];
}

/**
 * Checky, the companion: one Checky for the whole dashboard, drawn over the page. He sits next to the
 * logo, walks to what he shows, and answers questions in a chat with the answer on his board.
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
  const [seconds, setSeconds] = useState(0);
  /** The box he was dropped on: the next question is about it, and it is in the spotlight. */
  const [about, setAbout] = useState<ChatAbout | null>(null);
  const figureRef = useRef<HTMLDivElement>(null);
  const openTimer = useRef(0);
  /** Counts the drops, so the line of an older drop that comes late does nothing. */
  const drops = useRef(0);
  /** A drop waits for its line. */
  const checking = useRef(false);
  // The small and the full bubble are never shown together, so one ref holds the open one.
  const bubbleRef = useRef<HTMLDivElement>(null);
  // The field of the top bar when it opened the bubble: Escape gives the focus back to it, not to Checky.
  const openerRef = useRef<HTMLElement | null>(null);

  const { repo, view } = useMemo(() => viewOf(pathname), [pathname]);
  const chat = useCheckyChat(repo, persona);
  const running = chat.thinking;

  // A page arrived: count it, and close what he said on the last one. The chat stays; its board and
  // the box of the last page do not.
  if (route.key !== routeKey) {
    setRoute({ key: routeKey, visit: route.visit + 1, led: ledNext });
    setLedNext(false);
    setSmall(null);
    setFull(null);
    setAbout(null);
    chat.closeBoard();
  }

  const page = useMemo<CheckyPage>(
    () => ({ pathname, repo, view, visit: route.visit, first: sessionFirst && route.visit === 0, led: route.led }),
    [pathname, repo, view, route.visit, route.led, sessionFirst],
  );
  const info = repo !== null && loaded?.repo === repo ? loaded : null;
  const name = info?.displayName ?? repos.find((entry) => entry.name === repo)?.displayName ?? repo ?? "";
  const open = full !== null;
  const { api } = stage;

  const [spot] = useState(() => createSpot(stage.api));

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
    // The spotlight on a box lasts as long as the bubble is about it.
    setAbout(null);
    spot.clear("about");
    // The next bubble may open by itself (a tour stop): Escape there gives the focus to Checky.
    openerRef.current = null;
  };

  /** A stop of the tour gets its line late (the model line): its bubble stays, so the focus stays on Next. */
  const sceneLine = (line: string, mark: string | undefined) => {
    if (!full?.scene) return;
    setFull((current) => (current?.scene ? { ...current, line, mark, scene: { ...current.scene, text: line, mark } } : current));
    setLive(mark ? `${line} ${mark}` : line);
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
      sceneLine,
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
  // The tour takes the page: its boxes need the room the board covers, and its light is no owner's.
  const tourTakesOver = useEffectEvent(() => {
    spot.release();
    if (chat.board.open) chat.closeBoard();
  });
  // While the tour shows its stops he does nothing of his own.
  useEffect(() => {
    stage.touring(tour.active);
    if (tour.active) tourTakesOver();
  }, [stage, tour.active]);
  // He noticed a box by himself and waits there with a "!" for a click (docs/adr/0302).
  const hint = useCheckyNotice(api, page, tour.active);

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

  const startedAt = chat.startedAt;
  useEffect(() => {
    if (startedAt === null) return;
    const timer = window.setInterval(() => setSeconds(Math.round((Date.now() - startedAt) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [startedAt]);

  useEffect(
    () => () => {
      drops.current += 1;
    },
    [],
  );

  // He leads a click on a control with data-checky-go. In the capture phase of the window, so it runs before the link.
  useEffect(() => {
    const onClick = (event: MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const control = event.target instanceof Element ? event.target.closest<HTMLElement>("[data-checky-go]") : null;
      if (!control || !stage.ready()) return;
      if (!stage.leads(control)) return;
      // The click is held: he presses the control, then its real click goes through once.
      event.preventDefault();
      event.stopPropagation();
      stage.lead(control);
    };
    window.addEventListener("click", onClick, true);
    return () => window.removeEventListener("click", onClick, true);
  }, [stage]);

  const { closeBoard } = chat;
  const boardOpen = chat.board.open;

  const onBoardClose = () => {
    closeBoard();
    // The box the answer named was in the spotlight for the board. With the board closed he comes back.
    if (spot.clear("mention")) void api.walkTo("home");
  };

  // Escape closes the board first, then the bubble.
  const onEscape = useEffectEvent(() => {
    if (boardOpen) {
      onBoardClose();
      return;
    }
    const inside = document.activeElement?.closest(".checky-figure") != null;
    const opener = openerRef.current;
    api.closeBubble();
    if (inside) (opener?.isConnected ? opener : api.element())?.focus({ preventScroll: true });
  });

  // A click outside closes the bubble. The board is not outside: the user reads the answer there and asks on.
  useEffect(() => {
    if (!open) return;
    const onDown = (event: PointerEvent) => {
      const target = event.target;
      // A click on the field of the top bar opens the bubble again at once: closing first would only flicker.
      if (target instanceof Element && target.closest(".checky-figure, [data-checky-board]")) return;
      api.closeBubble();
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onEscape();
    };
    document.addEventListener("pointerdown", onDown, true);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown, true);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, api]);

  // The bubble is placed again when it opens and whenever its size changes: the chat grows with every
  // message, and a bubble placed for its old size would reach out of the window.
  const bubbleKey = full ? `full-${full.count}` : small ? `small-${small.count}` : "";
  useLayoutEffect(() => {
    stage.placeBubble();
    const element = bubbleRef.current;
    if (!element) return;
    const observer = new ResizeObserver(() => stage.placeBubble());
    observer.observe(element);
    return () => observer.disconnect();
  }, [stage, bubbleKey, info]);

  // The board opening or closing beside the page: the bubble keeps clear of it, and he stands at the
  // part of his box that shows. A window too narrow for both (a tablet) shows the board alone, as a phone.
  useLayoutEffect(() => {
    if (boardOpen && !stage.roomBesideBoard()) api.closeBubble();
    stage.boardMoved();
  }, [stage, api, boardOpen]);

  // The line of a tour stop can change while its bubble stays.
  const sceneText = full?.scene?.text;
  useLayoutEffect(() => {
    stage.placeBubble();
  }, [stage, sceneText]);

  /** A reply that names a box of this page: he walks there and puts it in the spotlight. */
  const pointAt = (reply: Extract<CheckyReply, { ok: true }>) => {
    // Not the title: it repeats the question, and a question about a box names that box.
    const box = matchBox(reply.mentions.join("\n")) ?? matchBox(reply.reply);
    // A box under the board that opens with the answer: its ring would be hidden and he would stand on the answer.
    if (!box || stage.coveredByBoard(box)) return;
    const visit = route.visit;
    box.scrollIntoView({ block: "center", behavior: api.still() ? "auto" : "smooth" });
    spot.claim("mention");
    void api.walkTo(box, { corner: true }).then(() => {
      if (api.page().visit === visit) spot.show("mention", box);
    });
  };

  /** What follows an answer in the chat, typed or saved. `asked` is the repository of the question. */
  const afterReply = (reply: CheckyReply | null, question: string, typed: boolean, asked: string) => {
    if (!reply) {
      // Not sent: a question runs already. The field keeps what was typed.
      if (typed) setText(question);
      return;
    }
    // Another repository is on screen now: the reply waits in the chat of its own, and this page has none of its boxes.
    if (api.page().repo !== asked) return;
    // A reply that came while the bubble was closed (another page, a click outside) opens it again. In an
    // open bubble the log of the chat announces it; a new bubble does not announce what it opens with.
    const closed = !api.bubbleOpen();
    if (closed) api.openBubble();
    if (!reply.ok) {
      if (typed) setText(question);
      api.setMood("oops", { once: true });
      if (closed) setLive(reply.error);
      return;
    }
    // On a phone the bubble gives way to the sheet with the answer; a tap on him brings the chat back.
    // A quick answer has no sheet: it stays in the bubble (docs/adr/0310).
    if (sheet() && !reply.quick) {
      api.closeBubble();
      setLive(reply.reply);
      return;
    }
    if (closed) setLive(reply.reply);
    // A quick answer opens no board, and only the board closing ends the light of a box it names (docs/adr/0310).
    // During the tour the light and he belong to its stop. Asked of the stage: this callback holds an older render.
    if (!reply.quick && !stage.toursNow()) pointAt(reply);
  };

  const sendQuestion = (question: string) => {
    if (repo === null) return;
    const asked = repo;
    // A scene with a field (the end of the tour) gives way to the chat.
    setFull((current) => (current?.scene ? { ...current, scene: undefined, mark: undefined } : current));
    setText("");
    setSeconds(0);
    void chat.send(question, about).then((reply) => afterReply(reply, question, true, asked));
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

  /** "Try the full answer" under a quick answer: the same question once more (docs/adr/0310). */
  const retry = (message: ChatMessage) => {
    if (message.retry) sendQuestion(message.retry);
  };

  const showBoard = (message: ChatMessage) => {
    if (!message.answerId) return;
    if (sheet()) api.closeBubble();
    void chat.reopen(message.answerId, message.title ?? "");
  };

  // Dropped on a box: he checks it for a moment, says what it means (a model line, docs/adr/0305), and the
  // next question is about it. During the tour the bubble belongs to its stop, so a drop there changes nothing.
  const onDrop = useEffectEvent((box: HTMLElement | null) => {
    drops.current += 1;
    const mine = drops.current;
    if (!box || tour.active || repo === null) {
      // Dragged away while he still looked at the last box: that one is over.
      if (checking.current) {
        checking.current = false;
        api.setMood(null);
        spot.clear("about");
      }
      return;
    }
    checking.current = true;
    const described = describeBox(box);
    // A click on him while he showed what he noticed (useCheckyNotice): that sentence stays in front.
    const noticed = box.dataset.checkyNoticed;
    const ask = askLine(box);
    const at = route.visit;
    spot.show("about", box, true);
    api.setMood("thinking");
    // After the line of the drop ("Good spot."), so his small bubble says he looks, until the line comes.
    window.setTimeout(() => {
      if (api.page().visit === at && !api.bubbleOpen()) api.sayMoment("checking", { ms: CHECK_MS + WAIT_MS });
    }, 0);
    // What he noticed he has looked at already: its line comes as soon as it is there.
    const looked = noticed === undefined ? new Promise((resolve) => window.setTimeout(resolve, CHECK_MS)) : null;
    void Promise.all([ask ? ask.line : null, looked]).then(([model]) => {
      if (drops.current !== mine) return;
      checking.current = false;
      api.setMood(null);
      if (api.page().visit !== at || !box.isConnected) {
        spot.clear("about");
        return;
      }
      // Without a model line (none within WAIT_MS, or it failed): the line of the box, without a mark, as it
      // can quote model text of the box (a headline).
      const fallback = noticed ?? described.line;
      const line = model ? (noticed ? `${noticed} ${model}` : model) : fallback;
      chat.say(line, { about: described.title, mark: model ? MARK_WRITTEN : undefined });
      // A read login is refused every question: he does not invite one.
      const asks = info?.canAsk === true;
      if (asks) chat.say(ABOUT_ASK);
      setLive(asks ? `${line} ${ABOUT_ASK}` : line);
      api.openBubble(undefined, { focus: true });
      // After the bubble opened: its closing of the last one clears the box.
      setAbout({ title: described.title, context: described.context, page: pathname, element: box });
      spot.show("about", box, true);
    });
  });
  useEffect(() => api.onDrop((box) => onDrop(box)), [api]);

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
    // The guided walk through the boxes of the briefing, as the "Show me" of its hero.
    if (view === "briefing" && info.briefing) chips.push(chip("show", "Show me", () => tour.walk()));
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
    // While a question runs (here or for another repository) a saved one would not be sent.
    for (const saved of chat.busy ? [] : info.saved.slice(0, 3)) {
      // A saved question answers in the chat and on the board, from its stored answer: the bubble stays.
      chips.push({
        id: `saved-${saved.answerId}`,
        label: shortLabel(saved.text),
        title: saved.text,
        run: () => {
          setSeconds(0);
          void chat.openSaved(saved).then((reply) => afterReply(reply, saved.text, false, repo));
        },
      });
    }
    if (info.tour.length > 0 && full?.nav) chips.push(chip("tour", "Show me around", tour.start));
    // The field of the top bar opens his bubble, so this chip is the way to the Ask page with every question.
    if (view !== "ask") chips.push(chip("questions", "All questions", () => router.push(withPersona(`/${repo}/ask`, persona))));
    return chips;
  };

  // The questions about the box he explained, under his last message while the chat is about it.
  const lastMessage = chat.messages.at(-1);
  const suggestions: BubbleChip[] =
    about && info?.canAsk === true && lastMessage?.from === "checky" && !chat.busy
      ? ABOUT_QUESTIONS.map((question) => ({ id: `about-${question}`, label: question, run: () => sendQuestion(question) }))
      : [];

  const withField = full !== null && full.scene?.field !== false && repo !== null && info?.canAsk === true;
  // A question of another repository runs: one at a time, so the field waits and says for what.
  const elsewhere = chat.elsewhere !== null ? (repos.find((entry) => entry.name === chat.elsewhere)?.displayName ?? chat.elsewhere) : null;

  return (
    <>
      <div className="checky-layer">
        <div ref={figureRef} className="checky-figure">
          <button
            type="button"
            className="checky-btn"
            aria-label={hint && !open ? HINT_LABEL : name ? `Checky. Ask me about ${name}` : "Checky"}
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
            {chat.busy && !open ? <span className="checky-badge">{seconds} s</span> : null}
            {hint && !open && !chat.busy ? (
              <span className="checky-hint" aria-hidden="true">
                !
              </span>
            ) : null}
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
              scene={full.scene ? { text: full.line, mark: full.mark, chips: full.scene.chips } : null}
              intro={full.line}
              introMark={full.mark}
              messages={chat.messages}
              thinkingLine={chat.thinkingLine}
              seconds={running ? seconds : null}
              suggestions={suggestions}
              chips={usualChips()}
              onShowBoard={showBoard}
              onRetry={retry}
              onClear={repo !== null ? chat.clear : null}
              field={
                withField
                  ? {
                      value: text,
                      placeholder: elsewhere ? `Still answering about ${elsewhere}` : about ? `Ask about ${about.title}` : full.placeholder,
                      label: `Ask Checky about ${about?.title ?? name}`,
                      onChange: setText,
                      onSubmit: submit,
                      disabled: chat.busy,
                      about: about
                        ? {
                            title: about.title,
                            onRemove: () => {
                              setAbout(null);
                              spot.clear("about");
                            },
                          }
                        : null,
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
      {/* Outside his layer: the board is a panel of the page, not a part of him that walks along. */}
      <CheckyBoard open={chat.board.open} title={chat.board.title} href={chat.board.href} busy={chat.board.loading || running} onClose={onBoardClose}>
        {/* The view streams from the server and can suspend. Without its own boundary the one around the
            companion in the root layout would hide him, and his stage would mount again at the seat. */}
        <Suspense fallback={<p className="text-sm text-muted-foreground">Drawing your answer…</p>}>{chat.boardView}</Suspense>
      </CheckyBoard>
    </>
  );
}
