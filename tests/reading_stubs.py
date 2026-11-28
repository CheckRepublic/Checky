"""Stub thinkers for the tests of the reading side (views, retrieval, answer.agent, checky ask).

The real feeders and detectors are built elsewhere. These stubs emit the input notes exactly
as the kind schemas describe them: a module map, personas, a documented decision and questions
in the repo frame, and per snapshot two metrics per module and two ranked findings with their
candidates and one code span.
"""

from __future__ import annotations

from checky.board.model import ALWAYS, Note, subject
from checky.board.store import Board
from checky.config import RepoConfig
from checky.llm.gateway import FakeGateway, ModelGateway
from checky.runner.manifest import Thinker, needs
from checky.runner.runner import Runner

ORDER_SERVICE = "server/src/main/java/com/example/shop/orders/service/OrderService.java"
INVOICE_SERVICE = "server/src/main/java/com/example/shop/billing/InvoiceService.java"
PERSONAS = {
    "cto": "What do I have to watch today?",
    "developer": "What is going on in my area?",
    "newcomer": "How does the system hang together?",
    "architect": "Where does the code deviate from the decisions?",
}


def question_note(repo: str, text: str | None, asked: str, persona: str = "", **payload) -> Note:
    about = ([subject("persona", persona)] if persona else []) + [subject("repo", repo)]
    return Note(kind="question", summary=f"Question: {text or 'the question of the persona'}", subject=about,
                payload={"text": text, "persona": persona, **payload}, valid_from=asked)


class StubFeed(Thinker):
    """Repo frame, E0: what feed.config and feed.docs write. ``questions`` are (text, asked, persona)."""

    id, type, level, stage, frame = "s.feed", "feeder", 0, 1, "repo"
    produces = ("module.map", "persona", "adr", "question")

    def __init__(self, questions=()):
        # (text, asked, persona) or (text, asked, persona, {payload fields such as scope and as_of})
        self.questions = [tuple(q) if len(q) == 4 else (*q, {}) for q in questions]

    def fingerprint(self, ctx):
        return self.questions

    def run(self, ctx):
        ctx.emit(Note(kind="module.map", summary="Files map to modules by their package under com.example.shop.",
                      subject=[subject("repo", ctx.repo.name)], valid_from=ALWAYS,
                      payload={"patterns": [{"pattern": "server/src/main/java/com/example/shop/{module}/**"}]}))
        for persona_id, implicit in PERSONAS.items():
            ctx.emit(Note(kind="persona", summary=f"Persona {persona_id} asks: {implicit}",
                          subject=[subject("persona", persona_id)], valid_from=ALWAYS,
                          payload={"persona_id": persona_id, "title": persona_id, "implicit_question": implicit}))
        ctx.emit(Note(kind="adr", summary="Decision ADR-0001: modules talk to each other only through their api package.",
                      subject=[subject("adr", "ADR-0001")], valid_from="2024-03-01T00:00:00Z",
                      payload={"adr_id": "ADR-0001", "title": "Modules talk through api", "origin": "documented",
                               "date": "2024-03-01", "decision": "Other modules use only api, domain and dto.",
                               "path": "docs/adr/0001-modules-talk-through-api.md"}))
        for text, asked, persona, extra in self.questions:
            ctx.emit(question_note(ctx.repo.name, text, asked, persona, **extra))


class StubSnapshot(Thinker):
    """Snapshot frame: what the metric thinkers, the detectors, evidence.spans and rank.score write.

    ``score`` is the score of the first finding. Another value replaces the ranked finding.
    ``bump`` is added to every metric. Another value replaces the metrics and nothing else.
    """

    id, level, stage, frame = "s.snapshot", 2, 2, "snapshot"
    consumes = needs("module.map")
    produces = ("metric.value", "finding.candidate", "code.span", "finding.ranked")

    def __init__(self, score: float = 0.42, bump: float = 0.0):
        self.score, self.bump = score, bump

    def fingerprint(self, ctx):
        return [self.score, self.bump]

    def run(self, ctx):
        head = ctx.frame.label == "head"
        metrics = []
        for module, instability in (("billing", 0.5), ("orders", 0.25)):
            instability += self.bump + (0.25 if head else 0)
            about = [subject("module", module)]
            metrics.append(ctx.emit(ctx.note(
                "metric.value", f"Module {module} has an instability of {instability}.", about,
                {"metric": "module.instability", "scope": "module", "value": instability, "details": {"ca": 1, "ce": 1},
                 "trend": "up" if head else "flat"})))
            metrics.append(ctx.emit(ctx.note(
                "metric.value", f"Module {module} is used by 1 other module.", about,
                {"metric": "module.fan_in", "scope": "module", "value": 1 + self.bump})))

        cycle = ctx.emit(ctx.note(
            "finding.candidate", "Modules billing and orders depend on each other in a cycle.",
            [subject("module", "billing"), subject("module", "orders")],
            {"detector": "cycle.module", "category": "architecture", "title": "Cycle between billing and orders",
             "measures": {"modules": 2, "weakest_edge": "billing->orders"},
             "locations": [{"path": INVOICE_SERVICE, "start": 3, "end": 3, "role": "import that closes the cycle"}],
             "graph_selectors": ["billing->orders", "orders->billing"], "modules": ["billing", "orders"],
             "files": [INVOICE_SERVICE]},
            finding_key="cycle.module:billing|orders"), sources=metrics)
        span = ctx.emit(ctx.note(
            "code.span", "Line 3 of InvoiceService.java imports the order service.", [subject("file", INVOICE_SERVICE)],
            {"path": INVOICE_SERVICE, "start": 3, "end": 3, "text": "import com.example.shop.orders.service.OrderService;",
             "language": "java", "commit": ctx.frame.commit, "role": "import that closes the cycle"},
            locator={"commit": ctx.frame.commit, "path": INVOICE_SERVICE, "start": 3, "end": 3}))
        ctx.relate(cycle, span, "evidence")
        hotspot = ctx.emit(ctx.note(
            "finding.candidate", "OrderService.java is complex and changes often.",
            [subject("file", ORDER_SERVICE), subject("module", "orders")],
            {"detector": "hotspot", "category": "change_risk", "title": "Hotspot OrderService.java",
             "measures": {"hotspot": 0.97}, "modules": ["orders"], "files": [ORDER_SERVICE]},
            finding_key=f"hotspot:{ORDER_SERVICE}"), sources=metrics)
        for rank, (candidate, score) in enumerate(((cycle, self.score), (hotspot, 0.2)), 1):
            ctx.emit(ctx.note(
                "finding.ranked", f"Fix {rank}: {candidate.payload['title']}.", candidate.subject,
                {"finding": candidate.id, "finding_key": candidate.finding_key, "detector": candidate.payload["detector"],
                 "title": candidate.payload["title"], "rank": rank, "score": score,
                 "factors": {"severity": 0.9, "reach": 0.5, "activity": 0.5, "confidence": 1.0}}),
                sources=[candidate])


def run_stubs(cfg: RepoConfig, board: Board, *extra: Thinker, questions=(), score: float = 0.42, bump: float = 0.0,
              gateway: ModelGateway | None = None) -> Runner:
    """One run of the stubs, with ``extra`` thinkers behind them."""
    runner = Runner(cfg, board, gateway=gateway or FakeGateway(), log=lambda _line: None,
                    thinkers=[StubFeed(questions), StubSnapshot(score, bump), *extra])
    runner.run()
    return runner
