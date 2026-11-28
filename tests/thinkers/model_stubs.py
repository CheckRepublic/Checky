"""Stub thinkers and a counting gateway for the tests of the model thinkers.

The real producers of these notes are other thinkers. The stubs emit the notes the way the kind
schemas describe them, so the model thinkers can run behind them.
"""

from __future__ import annotations

from typing import Any

from checky.board.model import ALWAYS, Note, subject
from checky.board.store import Board
from checky.config import RepoConfig
from checky.llm.gateway import FakeGateway, ModelResult
from checky.runner.manifest import Thinker
from checky.runner.runner import Runner

JAVA = "server/src/main/java/com/example/shop"
MODULES = ["billing", "orders", "inventory", "notifications", "shared"]


def root_note() -> Note:
    """An E0 note every stub derives its notes from."""
    return Note(kind="module.map", summary="Module map of the example", subject=[subject("repo", "shop")],
                payload={"patterns": [{"pattern": f"{JAVA}/{{module}}/**"}]}, valid_from=ALWAYS)


def module_of(index: int) -> str:
    return MODULES[index] if index < len(MODULES) else f"extra{index}"


class Findings(Thinker):
    """Per snapshot: the dependency graph, ``count`` candidates with one code span each, and the ranking.

    Finding 1 is a module cycle between billing and orders, the others are hubs. ``revision`` changes
    only the code span of finding 1. Finding 2 has a span of 100 lines. ``selector`` is the graph edge
    the evidence relation of finding 1 points to: another value changes that relation and no note.
    """

    id, type, level, stage, frame = "t.findings", "feeder", 2, 1, "snapshot"
    produces = ("module.map", "code.dependency_graph", "code.span", "finding.candidate", "finding.ranked")

    def __init__(self, count: int = 3, revision: int = 0, not_analysed: int | None = None,
                 selector: str = "billing->orders", shift: int = 0):
        self.count, self.revision, self.not_analysed, self.selector = count, revision, not_analysed, selector
        self.shift = shift  # moves every finding down by this many ranks, and changes no candidate

    def fingerprint(self, ctx):
        return [self.count, self.revision, self.not_analysed, self.selector, self.shift]

    def run(self, ctx):
        root = ctx.emit(root_note())
        graph = ctx.emit(
            ctx.note("code.dependency_graph", "Dependency graph with 5 modules and 1 edge.",
                     [subject("repo", ctx.repo.name)],
                     {"commit": ctx.frame.commit, "modules": [{"name": m, "files": 2, "loc": 40} for m in MODULES],
                      "module_edges": [{"src": "billing", "dst": "orders", "weight": 2}], "resolution": {"rate": 0.9}},
                     attachment={"files": ["SECRET_ATTACHMENT.java"], "file_module": [0], "modules": MODULES, "edges": []}),
            sources=[root])
        for i in range(self.count):
            module = module_of(i)
            path = f"{JAVA}/{module}/service/Service{i}.java"
            if i == 0:
                text = ("import com.example.shop.orders.service.OrderService;\n\n"
                        "    private final OrderService orders = new OrderService();")
                text += f"\n    // revision {self.revision}" if self.revision else ""
                payload = {"detector": "cycle.module", "category": "architecture",
                           "title": "Module cycle between billing and orders", "measures": {"modules": 2, "edges": 3},
                           "modules": ["billing", "orders"], "graph_selectors": ["billing->orders", "orders->billing"]}
                key, subj = "cycle.module:billing|orders", [subject("module", "billing"), subject("module", "orders")]
            else:
                lines = 100 if i == 1 else 3
                text = "\n".join(f"        int value{k} = {k};" for k in range(lines))
                payload = {"detector": "hub", "category": "architecture",
                           "title": f"Module {module} is a hub with {10 + i} incoming dependencies",
                           "measures": {"fan_in": 10 + i, "fan_out": 4}, "modules": [module], "graph_selectors": []}
                key, subj = f"hub:{module}", [subject("module", module)]
            end = 3 + len(text.splitlines()) - 1
            payload |= {"locations": [{"path": path, "start": 3, "end": end, "role": "import"}], "files": [path]}
            if i == self.not_analysed:
                payload["analysis_status"] = "not_analysed"
            span = ctx.emit(ctx.note(
                "code.span", f"Lines 3 to {end} of {path}", [subject("file", path)],
                {"path": path, "start": 3, "end": end, "text": text, "language": "java", "commit": ctx.frame.commit,
                 "url": "", "role": "import"},
                locator={"commit": ctx.frame.commit, "path": path, "start": 3, "end": end}))
            candidate = ctx.emit(ctx.note("finding.candidate", payload["title"] + ".", subj, payload, finding_key=key),
                                 sources=[graph])
            ctx.relate(candidate, span, "evidence")
            if i == 0:
                ctx.relate(candidate, graph, "evidence", selector=self.selector)
            ctx.emit(ctx.note(
                "finding.ranked", f"Rank {i + 1 + self.shift}: {payload['title']}.", subj,
                {"finding": candidate.id, "finding_key": key, "detector": payload["detector"], "title": payload["title"],
                 "rank": i + 1 + self.shift, "score": round(0.9 - 0.05 * i, 3),
                 "factors": {"severity": 0.9 if i == 0 else 0.5, "reach": 0.8, "activity": 0.7, "confidence": 1.0}}),
                sources=[candidate])


DRIFT_ITEMS = [
    {"type": "new_usage", "title": "New usage: billing uses orders", "direction": "neutral", "magnitude": 0.9,
     "measures": {"src": "billing", "dst": "orders", "weight_after": 2}, "modules": ["billing", "orders"],
     "graph_selectors": ["billing->orders"], "changes": ["pr:10"]},
    {"type": "cycle_added", "title": "New module cycle between billing and orders", "direction": "worse",
     "magnitude": 0.8, "measures": {"modules": ["billing", "orders"]}, "modules": ["billing", "orders"]},
    {"type": "new_usage", "title": "New usage: notifications uses billing", "direction": "neutral", "magnitude": 0.6,
     "measures": {"src": "notifications", "dst": "billing", "weight_after": 1},
     "modules": ["notifications", "billing"], "graph_selectors": ["notifications->billing"]},
    {"type": "metric_delta", "title": "Fan-out of inventory fell from 2 to 1", "direction": "better", "magnitude": 0.2,
     "measures": {"metric": "module.fan_out", "before": 2, "after": 1, "delta": -1, "relative": -0.5},
     "modules": ["inventory"]},
]
CHANGEPOINTS = [
    {"window_from": "2025-04-01", "window_to": "2025-06-30", "score": 0.9, "modules": ["billing", "orders"],
     "items": [0, 1], "title": "Billing and orders grow together"},
    {"window_from": "2026-07-01", "window_to": "2026-09-30", "score": 0.5, "modules": ["billing", "notifications"],
     "items": [2], "title": "Notifications start to use billing"},
]


class Drift(Thinker):
    """Per pair of snapshots: four drift items and, on request, two changepoints."""

    id, type, level, stage, frame = "t.drift", "feeder", 2, 3, "pair"
    produces = ("module.map", "drift.item", "drift.changepoint")

    def __init__(self, changepoints: bool = False):
        self.changepoints = changepoints

    def fingerprint(self, ctx):
        return [DRIFT_ITEMS, CHANGEPOINTS if self.changepoints else []]

    def run(self, ctx):
        root = ctx.emit(root_note())
        commits = {"from_commit": ctx.frame.commit_from, "to_commit": ctx.frame.commit}
        items = [ctx.emit(ctx.note("drift.item", item["title"] + ".",
                                   [subject("module", m) for m in item["modules"]] or [subject("repo", ctx.repo.name)],
                                   {**item, **commits}), sources=[root]) for item in DRIFT_ITEMS]
        for cp in CHANGEPOINTS if self.changepoints else []:
            ctx.emit(ctx.note("drift.changepoint", f"Changepoint: {cp['title']}.",
                              [subject("module", m) for m in cp["modules"]],
                              {**cp, **commits, "items": [items[i].id for i in cp["items"]]}),
                     sources=[items[i] for i in cp["items"]])


CHANGES = [
    {"change_id": "pr:10", "title": "Let billing read open orders from the order service", "pr_number": 10,
     "issue_numbers": [100], "merged_at": "2025-04-07T10:00:00Z", "files": 1, "modules": ["billing"],
     "intent": "Let billing read open orders from the order service. Invoices need the current order state."},
    {"change_id": "pr:20", "title": "Notify customers about invoices", "pr_number": 20,
     "merged_at": "2026-08-03T10:00:00Z", "files": 1, "modules": ["notifications"],
     "intent": "Notify customers about invoices. The notifier asks billing for the invoice state."},
    {"change_id": "pr:5", "title": "Extend order pricing, step 4", "pr_number": 5, "merged_at": "2024-10-14T10:00:00Z",
     "files": 1, "modules": ["orders"], "intent": "Extend order pricing, step 4."},  # before the first snapshot
    {"change_id": "commit:0a1b2c3d4e5f", "title": "Rework order pricing, step 9", "merged_at": "2025-06-16T10:00:00Z",
     "files": 3, "modules": ["inventory", "orders"], "commits": ["0a1b2c3d4e5f60718293a4b5c6d7e8f901234567"]},
]
EXTRA_CHANGE = {"change_id": "pr:22", "title": "Stock service no longer needs the string helper", "pr_number": 22,
                "merged_at": "2026-10-05T10:00:00Z", "files": 1, "modules": ["shared"],
                "intent": "Stock service no longer needs the string helper."}


# a change outside every window that reads like a decision, with the pull request it came from
DECISION_CHANGE = {"change_id": "pr:30", "title": "Migrate the shop to the event bus", "pr_number": 30,
                   "merged_at": "2026-01-12T10:00:00Z", "files": 40, "modules": ["billing", "inventory", "orders"],
                   "intent": "Migrate the shop to the event bus. Direct calls between services made releases slow."}
DECISION_PULL = {"number": 30, "title": "Migrate the shop to the event bus", "labels": [], "state": "closed",
                 "created_at": "2026-01-05T10:00:00Z", "url": "https://example.org/shop/pull/30",
                 "body": "Direct calls between services made releases slow. We looked at a shared database "
                         "and chose the event bus, because the modules stay apart."}


class Changes(Thinker):
    """Once per repo: four changes, one of them before the first snapshot. ``extra`` adds an unrelated one,
    ``decision`` one that reads like a decision, with its pull request."""

    id, type, level, stage, frame = "t.changes", "feeder", 1, 3, "repo"
    produces = ("module.map", "change", "github.pull_request")

    def __init__(self, extra: bool = False, decision: bool = False):
        self.extra, self.decision = extra, decision

    def fingerprint(self, ctx):
        return [self.extra, self.decision]

    def run(self, ctx):
        root = ctx.emit(root_note())
        for change in CHANGES + ([EXTRA_CHANGE] if self.extra else []) + ([DECISION_CHANGE] if self.decision else []):
            ref = subject("pr", str(change["pr_number"])) if change.get("pr_number") else \
                subject("commit", change["commits"][0])
            note = ctx.emit(ctx.note("change", f"Change {change['change_id']}: {change['title']}.",
                                     [ref, *(subject("module", m) for m in change["modules"])], change,
                                     valid_from=change["merged_at"]), sources=[root])
            if change is DECISION_CHANGE:
                pull = ctx.emit(Note(kind="github.pull_request", summary="Pull request #30 by a developer.",
                                     subject=[subject("pr", "30")], payload=DECISION_PULL,
                                     valid_from=DECISION_PULL["created_at"], locator={"url": DECISION_PULL["url"]}))
                ctx.relate(note, pull, "relates_to")


class Reviews(Thinker):
    """Once per repo: the given lines of a review log, as feed.reviews reads them. The last line per decision
    is the one in force."""

    id, type, level, stage, frame = "t.reviews", "feeder", 0, 3, "repo"
    produces = ("adr.review",)

    def __init__(self, *entries: dict[str, Any]):
        self.entries = list(entries)

    def fingerprint(self, ctx):
        return self.entries

    def run(self, ctx):
        last = {entry["adr_id"]: index for index, entry in enumerate(self.entries)}
        for index, entry in enumerate(self.entries):
            refs = entry.get("refs") or {}
            ctx.emit(Note(kind="adr.review", summary=f"{entry['reviewer']} {entry['verdict']} {entry['adr_id']}.",
                          subject=[subject("adr", entry["adr_id"]), *(subject("pr", str(n)) for n in refs.get("prs", []))],
                          payload={**entry, "line": index + 1,
                                   "in_force": last[entry["adr_id"]] == index and entry["verdict"] != "withdrawn"},
                          valid_from=entry["at"]))


def adr(adr_id: str, title: str, date: str, decision: str, modules: tuple[str, ...] = (), origin: str = "documented",
        status: str = "accepted") -> dict[str, Any]:
    return {"adr_id": adr_id, "title": title, "origin": origin, "adr_status": status, "date": date,
            "context": "The shop has several modules.", "decision": decision,
            "consequences": "Services stay private to their module.", "modules": list(modules)}


ADR_API = adr("0001", "Modules talk through their api package", "2024-06-03",
              "A module may use another module only through its packages api, domain and dto.")
ADR_BILLING = adr("0002", "Billing reads orders only through the orders api", "2024-09-01",
                  "The module billing may read orders only through the api package of orders.", ("billing", "orders"))
ADR_INVOICES = adr("0003", "Billing owns invoices", "2025-01-10", "Only billing writes invoices.", ("billing",))
ADR_PACKAGE = adr("0004", "Every package has one owner", "2025-02-01", "One team owns each package.")
ADR_DRAFT = adr("derived-1a2b3c4d", "Keep billing and orders apart", "2024-12-01",
                "The changes suggest that the team decided to keep billing and orders apart.", ("billing", "orders"),
                origin="derived", status="proposed")


class Decisions(Thinker):
    """Once per repo: the given decisions, as feed.docs would read them from files."""

    id, type, level, stage, frame = "t.decisions", "feeder", 0, 3, "repo"
    produces = ("adr",)

    def __init__(self, *decisions: dict[str, Any]):
        self.decisions = list(decisions)

    def fingerprint(self, ctx):
        return [d["adr_id"] for d in self.decisions]

    def run(self, ctx):
        for decision in self.decisions:
            payload = {k: v for k, v in decision.items() if k != "modules"}
            ctx.emit(Note(kind="adr", summary=f"Decision {decision['adr_id']}: {decision['title']}.",
                          subject=[subject("adr", decision["adr_id"]),
                                   *(subject("module", m) for m in decision["modules"])],
                          payload=payload, valid_from=f"{decision['date']}T00:00:00Z"))


class Judgments(Thinker):
    """Per snapshot: ``count`` judgments, two per module, as judge.finding would write them."""

    id, type, level, stage, frame = "t.judgments", "feeder", 3, 2, "snapshot"
    produces = ("module.map", "judgment")

    def __init__(self, count: int = 4):
        self.count = count

    def fingerprint(self, ctx):
        return self.count

    def run(self, ctx):
        root = ctx.emit(root_note())
        for i in range(self.count):
            module = module_of(i // 2)
            ctx.emit(ctx.note("judgment", f"Confirmed: finding {i} in {module}.", [subject("module", module)],
                              {"finding": root.id, "verdict": "confirmed",
                               "claim": f"Finding {i}: the module {module} depends on too many other modules.",
                               "impact": "A change here reaches many other modules.",
                               "action": "Split the module along its two responsibilities.", "confidence": "medium",
                               "evidence": [{"note": root.id}]}), sources=[root])


class Gateway(FakeGateway):
    """Counts the calls. Can report tokens per call and can change single answers.

    ``answer(purpose, text, data)`` gets the thinker id, the user text or the state, and the fake
    answer. What it returns is the answer.
    """

    def __init__(self, tokens: int = 0, answer=None):
        self.tokens, self.answer, self.calls = tokens, answer, []

    def _result(self, purpose: str, text: Any, data: dict, model: str, **extra) -> ModelResult:
        self.calls.append({"purpose": purpose, "text": text, **extra})
        if self.answer:
            data = self.answer(purpose, text, data)
        return ModelResult(data, model=model, provider="fake", input_tokens=self.tokens)

    def claude(self, *, purpose, system, user, schema, fake, model=None, max_tokens=2000, effort=None):
        return self._result(purpose, user, fake(), "fake-claude", system=system, schema=schema)

    def jev(self, *, purpose, state, questions, fake):
        return self._result(purpose, state, fake(), "fake-jev", questions=questions)

    def count(self, purpose: str) -> int:
        return sum(1 for c in self.calls if c["purpose"] == purpose)


def run_thinkers(cfg: RepoConfig, board: Board, thinkers: list[Thinker], gateway: FakeGateway | None = None) -> Runner:
    runner = Runner(cfg, board, gateway=gateway or Gateway(), thinkers=thinkers, log=lambda _m: None)
    runner.run()
    return runner


def frame_key(runner: Runner, label: str) -> str:
    return next(f.key for f in runner.frames if f.label == label)


def run_record(board: Board, thinker: str, frame: str) -> dict[str, Any]:
    """The last run of a thinker in a frame."""
    return [r for r in board.runs() if r["thinker"] == thinker and r["frame_key"] == frame][-1]


def sources_of(board: Board, note: Note) -> set[str]:
    return {r.dst for r in board.outgoing(note.id, "derived_from")}
