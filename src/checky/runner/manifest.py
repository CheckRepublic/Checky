"""What a thinker is and what it gets when it runs.

A thinker gets notes and gives back notes and relations. It never writes to the board
itself, knows no other thinker and has no memory except the board.
"""

from __future__ import annotations

import inspect
import os
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cache
from typing import Any, ClassVar, TypeVar

from checky.board.caps import finding_caps
from checky.board.gate import WriteGate
from checky.board.model import ALWAYS, Frame, Note, Rejection, Relation, content_hash
from checky.board.store import Board
from checky.config import RepoConfig
from checky.gitrepo import GitRepo
from checky.llm.answers import Answers
from checky.llm.gateway import BudgetExceeded, ModelError, ModelGateway, ModelResult

THINKER_TYPES = ("feeder", "deterministic", "decision_model", "llm")
FRAME_TYPES = ("repo", "snapshot", "pair")
# the name of a level, for a view that draws the thinkers by level
LEVELS = {0: "observation", 1: "model", 2: "signal", 3: "insight", 4: "topic"}
AUTO_SOURCE_LIMIT = 50  # inputs of a kind with more notes than this become sources only when named
# Which of the visible notes of a kind are input (docs/adr/0330). "all": every one. "own": only those whose
# payload.commit is a commit of the frame, the snapshot or one of the two of a pair. "history": in a snapshot
# frame only the commit notes its history can reach: authored up to its commit date, or ancestors of its commit.
SCOPES = ("all", "own", "history")


@dataclass(frozen=True)
class Consumes:
    kind: str
    optional: bool = False
    read: bool = True  # False: the thinker never reads these notes, the runner loads only their ids
    # Not "all": the runner leaves the other notes out of the input set and out of ctx.inputs alike, so a
    # thinker that reads more than it declares misses notes in a test instead of going stale on a board.
    scope: str = "all"


def needs(*kinds: str) -> tuple[Consumes, ...]:
    return tuple(Consumes(k) for k in kinds)


def optional(*kinds: str) -> tuple[Consumes, ...]:
    return tuple(Consumes(k, optional=True) for k in kinds)


def own(*kinds: str) -> tuple[Consumes, ...]:
    """Required kinds of which a run sees only the notes of its own commits, for example its ``repo.snapshot``."""
    return tuple(Consumes(k, scope="own") for k in kinds)


def after(*kinds: str) -> tuple[Consumes, ...]:
    """Optional kinds that a thinker does not read. They place it behind their writers in a run, and a change
    in them makes it run again, as with ``optional``; ``ctx.inputs`` does not give them."""
    return tuple(Consumes(k, optional=True, read=False) for k in kinds)


@cache
def source_hash(module_name: str) -> str:
    """Hash of the source of a module and of every module of ``checky.thinkers`` it uses, directly or through
    another one. Part of the input set of a thinker, so changed code runs again without a new ``version``.
    Code outside ``checky.thinkers`` is not part of it: a change there that alters results still needs one."""
    names, todo = set(), [module_name]
    while todo:
        name = todo.pop()
        if name in names or name not in sys.modules:
            continue
        names.add(name)
        for value in vars(sys.modules[name]).values():
            used = value.__name__ if inspect.ismodule(value) else getattr(value, "__module__", None)
            if isinstance(used, str) and used.startswith("checky.thinkers."):
                todo.append(used)
    sources = {}
    for name in sorted(names):
        try:
            sources[name] = inspect.getsource(sys.modules[name])
        except (OSError, TypeError):  # a module without a file, for example one typed into a console
            sources[name] = ""
    return content_hash(sources)


class Thinker:
    """Base class and manifest. One subclass per row of the catalogue, one module per subclass.

    frame: "repo" runs once per repo and sees every note. "snapshot" runs once per snapshot and
    sees the notes of that snapshot, of the repo frame and of the pairs that end at it. "pair" runs
    once per pair of snapshots and sees both snapshots, the pair itself and the repo frame.
    """

    id: ClassVar[str] = ""
    version: ClassVar[str] = "1.0.0"
    type: ClassVar[str] = "deterministic"
    level: ClassVar[int] = 1
    stage: ClassVar[int] = 1
    frame: ClassVar[str] = "snapshot"
    detail: ClassVar[str] = "key"  # "key": only key snapshots and pairs. "all": also the light ones in between
    consumes: ClassVar[tuple[Consumes, ...]] = ()
    produces: ClassVar[tuple[str, ...]] = ()
    # A thinker that reads no note names what it reads instead: "git clone", "GitHub cache". A view draws
    # these as the first inputs of the pipeline (docs/adr/0294).
    sources: ClassVar[tuple[str, ...]] = ()
    trigger: ClassVar[str] = "on_new_input"  # on_new_input | schedule | on_question
    budget_tokens: ClassVar[int] = 0  # model thinkers: tokens one run may use
    # Seconds one run may take. A run past it ends as failed, the others go on (docs/adr/0294). 0: the default of
    # the runner, CHECKY_THINKER_TIMEOUT_SECONDS or 30 minutes. A thinker that reads the whole history sets more.
    timeout_seconds: ClassVar[int] = 0
    # model thinkers only: what the model does here and why a rule cannot do that job, in one or two plain
    # sentences of about 25 words. The manifest of an export carries it, and the Runs page shows it next to
    # the thinker chip, which already says LLM or decision model: start with the verb, not with "A model".
    model_use: ClassVar[str] = ""

    def token_budget(self, ctx: RunContext) -> int:
        """Tokens one run may use, 0 for no limit. A thinker whose budget is a setting overrides this."""
        return self.budget_tokens

    def fingerprint(self, ctx: RunContext) -> Any:
        """Anything besides the input notes that changes the result: configuration, or for a
        feeder the state of its source. Part of the input-set hash, so a change causes a new run."""
        return None

    def run(self, ctx: RunContext) -> None:
        raise NotImplementedError

    def after_round(self) -> None:
        """Called once when a round has ended. For what a thinker holds across its runs and must give back,
        such as worker processes: `checky watch` is one process that lives for days."""


class ReadOnlyBoard:
    """What a thinker may do with the board besides its declared inputs: look things up."""

    def __init__(self, board: Board):
        self._board = board

    def get(self, note_id: str) -> Note | None:
        return self._board.get(note_id)

    def get_many(self, ids: Iterable[str]) -> list[Note]:
        return self._board.get_many(ids)

    def notes(self, kind: str | None = None, **kw: Any) -> list[Note]:
        return self._board.notes(kind, **kw)

    def note_ids(self, kind: str, frames: list[str] | None = None) -> list[str]:
        """The ids that ``notes(kind, frames=frames)`` gives, without reading the notes: for a fingerprint."""
        return self._board.note_ids(kind, frames)

    def is_current(self, note_id: str) -> bool:
        return self._board.is_current(note_id)

    def analysis_completed(self, thinker: str, frame_key: str) -> bool:
        return self._board.analysis_completed(thinker, frame_key)

    def search(self, text: str, limit: int = 20, kinds: Iterable[str] | None = None) -> list[Note]:
        return self._board.search(text, limit, kinds)

    def outgoing(self, note_id: str, type_: str | None = None, current_only: bool = True,
                 models: str | None = None) -> list[Relation]:
        """Relations that start at a note. ``current_only=False`` also gives those of replaced runs.
        ``models`` keeps only what runs with this model identity (``ctx.models.identity``) stated."""
        return self._board.outgoing(note_id, type_, current_only, models=models)

    def incoming(self, note_id: str, type_: str | None = None, current_only: bool = True,
                 models: str | None = None) -> list[Relation]:
        return self._board.incoming(note_id, type_, current_only, models=models)

    def attachment(self, note: Note) -> Any:
        return self._board.attachment(note)

    def finding_caps(self, frames: list[str] | None = None) -> dict[str, dict[str, int | None]]:
        """The cap per snapshot and detector that the current findings were written under (board/caps.py)."""
        return finding_caps(self._board, frames)


class LazyInputs(Mapping[str, list[Note]]):
    """The input notes of a run by kind, read from the board when something first asks for a kind. The runner
    needs only the ids to see that it has processed an input set before, and decoding every note of every
    step for that was most of an idle round."""

    def __init__(self, board: Board, ids: dict[str, list[str]]):
        self._board, self._ids = board, ids
        self._notes: dict[str, list[Note]] = {}

    def __getitem__(self, kind: str) -> list[Note]:
        if kind not in self._notes:
            # the ids are those of current notes, sorted, and a note never changes under its id: the same
            # list that reading them by kind and frame gave
            self._notes[kind] = self._board.get_many(self._ids[kind])
        return self._notes[kind]

    def __contains__(self, kind: object) -> bool:
        return kind in self._ids  # the default of Mapping would read the notes

    def __iter__(self) -> Iterator[str]:
        return iter(self._ids)

    def __len__(self) -> int:
        return len(self._ids)


JEV_PARALLEL = 8  # requests to the decision model that are open at the same time, unless CHECKY_JEV_PARALLEL says so
CLAUDE_PARALLEL = 8  # requests to Claude of one run that are open at the same time, unless CHECKY_CLAUDE_PARALLEL says so
T = TypeVar("T")


def _parallel(name: str, default: int) -> int:
    value = os.environ.get(name, "").strip()
    if not value:
        return default
    if not value.isdigit() or int(value) < 1:
        raise ValueError(f"{name} must be a whole number of 1 or more, not {value!r}")
    return int(value)


def jev_parallel() -> int:
    """How many requests to the decision model may be open at once. 1 sends them one after the other."""
    return _parallel("CHECKY_JEV_PARALLEL", JEV_PARALLEL)


def claude_parallel() -> int:
    """How many requests to Claude of one run may be open at once. 1 sends them one after the other."""
    return _parallel("CHECKY_CLAUDE_PARALLEL", CLAUDE_PARALLEL)


class BoundModels:
    """The model gateway of one run. Adds usage to the run and enforces the thinker's token budget.

    A call that ends in an exception after a paid attempt counts too: the exception carries the usage,
    whether the answer was refused, the service failed on a retry, or a spending limit stopped the retry.
    """

    def __init__(self, gateway: ModelGateway, ctx: RunContext):
        self._gateway, self._ctx = gateway, ctx
        self.mode = gateway.mode
        # The mode and the models this thinker gets: part of what "same input" means for a model. The runner
        # hashes the same value into the input set and records it with the run, so ``run_identity`` is equal.
        self.identity = self.run_identity = gateway.identity_for(ctx.thinker.id)
        # Live answers are kept by their request, so the same request is not paid for twice (docs/adr/0316).
        self._answers = Answers.from_env() if gateway.mode == "live" else None
        self._asked: list[str] = []  # the keys of the answers this run used
        self._ahead: dict[str, tuple[ModelResult | ModelError, float]] = {}  # answers of jev_ahead, by request
        self._counting = threading.Lock()  # the requests of ``together`` count into the same run

    def _account(self, call: Callable[[], ModelResult], kind: str = "llm", seconds: float | None = None) -> ModelResult:
        started = time.monotonic()
        try:
            result = call()
        except ModelError as err:
            if err.result is not None:  # no answer came back, but an attempt was paid for
                with self._counting:
                    self._ctx.add_usage(err.result)
            raise
        self._came_in(kind, result, time.monotonic() - started if seconds is None else seconds)
        return result

    def _came_in(self, kind: str, result: ModelResult, seconds: float) -> None:
        with self._counting:
            self._ctx.add_usage(result)
            if self._ctx.on_call is not None:  # a reader who waits sees every answer come in
                self._ctx.on_call(kind, result, seconds)

    def _check_budget(self) -> None:
        budget = self._ctx.thinker.token_budget(self._ctx)
        if budget and self._ctx.input_tokens + self._ctx.output_tokens >= budget:
            raise BudgetExceeded(f"token budget of {self._ctx.thinker.id} reached ({budget})")

    def _ask(self, request: dict[str, Any], call: Callable[[], ModelResult], kind: str = "llm") -> ModelResult:
        """The kept answer to this request, or a call whose answer is kept. A kept answer costs nothing and
        is not held back by the token budget."""
        key = None
        if self._answers is not None:
            key = self._answers.key({"identity": self.identity, **request})
            self._asked.append(key)
            if (kept := self._answers.get(key)) is not None:
                self._came_in(kind, kept, 0.0)  # a kept answer comes in too, at once
                return kept
        self._check_budget()
        result = self._account(call, kind)
        if key is not None:
            self._answers.put(key, result)
        return result

    def forget(self) -> None:
        """Drop the kept answers this run used. The runner calls it when the run failed or something of its
        output was refused: the same answer would be refused again, so the next run asks anew."""
        if self._answers is not None:
            self._answers.forget(self._asked)

    def claude(self, *, system: str, user: str, schema: dict[str, Any], fake: Callable[[], dict[str, Any]],
               model: str | None = None, max_tokens: int = 2000, effort: str | None = None) -> ModelResult:
        return self._ask(
            {"claude": {"system": system, "user": user, "schema": schema, "model": model, "max_tokens": max_tokens,
                        "effort": effort}},
            lambda: self._gateway.claude(purpose=self._ctx.thinker.id, system=system, user=user, schema=schema,
                                         fake=fake, model=model, max_tokens=max_tokens, effort=effort)
        )

    def jev(self, *, state: Any, questions: dict[str, dict[str, Any]],
            fake: Callable[[], dict[str, dict[str, Any]]]) -> ModelResult:
        request = {"jev": {"state": state, "questions": questions}}
        ahead = self._ahead.pop(Answers.key(request), None)
        if ahead is not None:  # jev_ahead asked already: the answer, or the reason there is none, comes in here
            outcome, seconds = ahead
            self._check_budget()

            def answered() -> ModelResult:
                if isinstance(outcome, ModelError):
                    raise outcome
                return outcome

            return self._account(answered, "decision_model", seconds)
        return self._ask(
            request,
            lambda: self._gateway.jev(purpose=self._ctx.thinker.id, state=state, questions=questions, fake=fake),
            "decision_model",
        )

    def together(self, asks: list[Callable[[], T]]) -> Iterator[Callable[[], T]]:
        """Send the requests of a run at the same time, up to ``claude_parallel()`` at once, and give their
        outcomes back in the order of ``asks``: each one returns what its ask returned, or raises what it
        raised. The thinker reads them one after the other and writes to the board as before; only the
        waiting for the models overlaps (docs/adr/0336). An ask may call the models, never the board.
        Without live models the asks run one after the other, when their outcome is read."""
        workers = min(claude_parallel(), len(asks))
        if self.mode != "live" or workers < 2:
            yield from asks
            return
        pool = ThreadPoolExecutor(max_workers=workers)
        try:
            for future in [pool.submit(ask) for ask in asks]:
                yield future.result
        finally:  # a run that stops early starts no request that is still waiting
            pool.shutdown(wait=True, cancel_futures=True)

    def jev_ahead(self, requests: list[tuple[Any, dict[str, dict[str, Any]]]]) -> None:
        """Send the (state, questions) requests of a run to the decision model at the same time, up to
        ``jev_parallel()`` at once. Nothing else changes for the thinker: its later ``jev`` call with the same
        request gets the answer, or raises what the request raised, and usage is counted there, in the
        order of the calls. Only live requests are sent ahead. A kept answer is not asked again.

        An answer is kept as soon as it is in, so a run that stops early pays no answer twice. Its tokens
        then count in the usage log and not in the run. The token budget of the thinker is checked before
        the requests go out and again at each ``jev`` call, so it can be passed by the requests in flight.
        """
        workers = jev_parallel()
        if self.mode != "live" or len(requests) < 2 or workers < 2:
            return
        open_requests = {}
        for state, questions in requests:
            key = Answers.key({"jev": {"state": state, "questions": questions}})
            kept = self._answers is not None and self._answers.get(Answers.key(
                {"identity": self.identity, "jev": {"state": state, "questions": questions}})) is not None
            if not kept and key not in self._ahead:
                open_requests[key] = (state, questions)
        if len(open_requests) < 2:
            return
        self._check_budget()

        def ask(request: tuple[Any, dict[str, dict[str, Any]]]) -> tuple[ModelResult | ModelError, float]:
            started = time.monotonic()
            try:
                outcome: ModelResult | ModelError = self._gateway.jev(
                    purpose=self._ctx.thinker.id, state=request[0], questions=request[1], fake=dict)
            except ModelError as err:
                outcome = err
            return outcome, time.monotonic() - started

        with ThreadPoolExecutor(max_workers=workers) as pool:
            outcomes = list(pool.map(ask, open_requests.values()))
        for (key, (state, questions)), (outcome, seconds) in zip(open_requests.items(), outcomes, strict=True):
            self._ahead[key] = (outcome, seconds)
            if self._answers is not None and isinstance(outcome, ModelResult):
                kept_key = self._answers.key({"identity": self.identity, "jev": {"state": state, "questions": questions}})
                self._answers.put(kept_key, outcome)
                self._asked.append(kept_key)


class RunContext:
    """Everything one run of one thinker may use."""

    def __init__(self, *, thinker: Thinker, repo: RepoConfig, frame: Frame, frames: list[Frame], git: GitRepo,
                 board: Board, gate: WriteGate, gateway: ModelGateway, inputs: Mapping[str, list[Note]],
                 settings: dict[str, Any], log: Callable[[str], None]):
        self.thinker, self.repo, self.frame, self.frames, self.git = thinker, repo, frame, frames, git
        self.board = ReadOnlyBoard(board)
        self.settings = settings  # {"ranking": {...}} and other shared configuration
        self.models = BoundModels(gateway, self)
        self._board, self._gate, self._inputs, self._log = board, gate, inputs, log
        self.notes: list[Note] = []
        self.kept: list[str] = []
        self.relations: list[Relation] = []
        self.packs: dict[str, list[str]] = {}
        self.rejected: list[Rejection] = []
        self.input_tokens = self.output_tokens = 0
        self.cost_usd = 0.0
        self.models_used: set[str] = set()
        self.on_progress: Callable[[int, int], None] | None = None  # set by the runner
        self.on_call: Callable[[str, ModelResult, float], None] | None = None  # set by the runner

    def progress(self, done: int, total: int) -> None:
        """Say how far a long run is: ``done`` of ``total`` pieces of work. Only for a reader who waits."""
        if self.on_progress is not None:
            self.on_progress(done, total)

    # ---- reading ----

    def inputs(self, kind: str, frame: str | None = None) -> list[Note]:
        """The current notes of a consumed kind that this frame can see, sorted by id."""
        if kind not in self._inputs:
            raise KeyError(f"{self.thinker.id} does not declare {kind} in its manifest, or only to run after it")
        notes = self._inputs[kind]
        return [n for n in notes if n.frame == frame] if frame else notes

    def one(self, kind: str, frame: str | None = None) -> Note | None:
        """The single note of a kind for this snapshot, for example its dependency graph.

        Notes of the snapshot's own frame come first. Feeders run in the repo frame and mark the
        snapshot in ``payload.commit``, so a note with the commit of this snapshot matches too.
        """
        own = self.inputs(kind)
        if frame is not None or self.frame.type == "snapshot":
            key = frame or self.frame.key
            notes, own = own, [n for n in own if n.frame == key]
            if not own:
                commit = self.frame.commit if frame is None else None
                own = [n for n in notes if commit and n.payload.get("commit") == commit]
        if len(own) > 1:  # picking one by its id would be a guess, and the run would look fine
            raise LookupError(f"{self.thinker.id} asked for one {kind} note in {self.frame.key}, there are {len(own)}")
        return own[0] if own else None

    def attachment(self, note: Note) -> Any:
        return self._board.attachment(note)

    def finding_caps(self, frames: list[str] | None = None) -> dict[str, dict[str, int | None]]:
        """The cap per snapshot and detector that the current findings were written under (board/caps.py)."""
        return finding_caps(self._board, frames)

    def snapshot_frames(self) -> list[Frame]:
        return [f for f in self.frames if f.type == "snapshot"]

    def read_file(self, path: str, commit: str | None = None) -> str:
        return self.git.read_text(commit or self.frame.commit, path)

    def log(self, message: str) -> None:
        self._log(f"  {self.thinker.id}: {message}")

    # ---- writing (collected, then checked by the gate after run() returns) ----

    def note(self, kind: str, summary: str, subject: list[dict[str, str]], payload: dict[str, Any], **kw: Any) -> Note:
        """Build a note. valid_from defaults to the date of the frame's commit."""
        kw.setdefault("valid_from", self.frame.date or ALWAYS)
        return Note(kind=kind, summary=summary, subject=subject, payload=payload, **kw)

    def emit(self, note: Note, sources: Iterable[Note | str] | None = None,
             pack: Iterable[Note | str] | None = None) -> Note | None:
        """Hand a note to the gate. Returns the note with its id, or None when its schema check failed.

        sources: the notes this one was derived from. Leave empty and the runner uses the inputs
        of the run (kinds with more than 50 input notes only when named here).
        pack: model thinkers only. The evidence pack that was sent to the model for this note.
        """
        note.frame = self.frame.key
        reason = self._gate.check_note(note, self.thinker.type, self.thinker.level)
        if reason:
            self.rejected.append(Rejection("note", reason, note.kind, note.summary[:200]))
            return None
        self.notes.append(note)
        if note.level >= 1 or sources is not None:
            for src in self._default_sources() if sources is None else sources:
                self.relate(note, src, "derived_from")
        if pack is not None:
            self.packs[note.id] = sorted({p if isinstance(p, str) else p.id for p in pack})
        return note

    def keep(self, note: Note) -> Note:
        """Carry a note of an earlier run of this thinker over unchanged, so it stays current.

        Use it when the part of the input a note was made from has not changed, for example a
        judgment whose finding and evidence are the same as before. The model is not asked again.
        """
        if note.thinker != self.thinker.id or not note.id:
            raise ValueError("a thinker can only keep its own notes")
        if note.id not in self.kept:
            self.kept.append(note.id)
        return note

    def relate(self, src: Note | str, dst: Note | str, type_: str, selector: str = "",
               confidence: float | None = None) -> None:
        src_id = src if isinstance(src, str) else src.id
        dst_id = dst if isinstance(dst, str) else dst.id
        if src_id and dst_id and src_id != dst_id:
            self.relations.append(Relation(src_id, dst_id, type_, selector, confidence))

    def reject(self, what: str, reason: str, kind: str = "", summary: str = "") -> None:
        """Record something the thinker itself refused, for example a model answer that failed a check."""
        self.rejected.append(Rejection(what, reason, kind, summary[:200]))

    def add_usage(self, result: ModelResult) -> None:
        self.input_tokens += result.input_tokens
        self.output_tokens += result.output_tokens
        self.cost_usd += result.cost_usd
        self.models_used.add(result.model)

    def _default_sources(self) -> list[Note]:
        out: list[Note] = []
        for notes in self._inputs.values():
            if len(notes) <= AUTO_SOURCE_LIMIT:
                out.extend(notes)
        if not out:  # only large kinds as input: then all of them are the source
            for notes in self._inputs.values():
                out.extend(notes)
        return out
