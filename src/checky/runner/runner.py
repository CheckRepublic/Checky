"""The runner: finds the thinkers, checks the catalogue, and runs one loop for all of them.

Order is topological over the kinds each thinker reads and writes, ties broken by id.
A thinker runs exactly once per input set. There is no cache: the board itself remembers
in ``runs`` which input set a thinker has already processed.
"""

from __future__ import annotations

import importlib
import logging
import math
import os
import pkgutil
import signal
import threading
import time
import traceback
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any

from checky import kinds as kind_registry
from checky.board.gate import MODEL_TYPES, WriteGate
from checky.board.model import Frame, Note, content_hash
from checky.board.store import Board
from checky.config import RepoConfig, load_ranking
from checky.gitrepo import GitRepo
from checky.llm.gateway import BudgetExceeded, ModelGateway, ModelUnavailable, build_gateway
from checky.llm.usage import budget_state
from checky.reviews import FOLLOWED, affected, read_lines
from checky.runner.manifest import (
    FRAME_TYPES,
    SCOPES,
    THINKER_TYPES,
    Consumes,
    LazyInputs,
    RunContext,
    Thinker,
    source_hash,
)
from checky.runner.status import StatusFile

log = logging.getLogger("checky.runner")


DEFAULT_TIMEOUT_SECONDS = 1800


class ThinkerTimeout(BaseException):
    """A run took longer than its thinker may take. Not an Exception, so a thinker that catches every error of a
    model call does not swallow it."""


def timeout_of(thinker: Thinker) -> int:
    """Seconds one run of the thinker may take: its own limit, else CHECKY_THINKER_TIMEOUT_SECONDS, else 30 min."""
    return thinker.timeout_seconds or int(os.environ.get("CHECKY_THINKER_TIMEOUT_SECONDS") or DEFAULT_TIMEOUT_SECONDS)


@contextmanager
def time_limit(seconds: int, what: str) -> Iterator[None]:
    """Raise ThinkerTimeout in the block after ``seconds``. A signal needs the main thread and a Unix system:
    elsewhere, for example in a test that runs the runner in a thread, the block runs without a limit."""
    if seconds <= 0 or threading.current_thread() is not threading.main_thread() or not hasattr(signal, "SIGALRM"):
        yield
        return

    def expired(_signum: int, _frame: Any) -> None:
        minutes = f"{seconds // 60} min" if seconds >= 60 else f"{seconds} s"
        raise ThinkerTimeout(f"timed out after {minutes}, the time limit of {what}")

    before = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)


def answer_line(data: Any) -> str | None:
    """The answers of a decision model in a few words: "sort = feature (0.92)", "plausible = 0.90". At most two
    questions. An answer is a choice with a confidence, a score with a confidence, or a probability (noul)."""
    if not isinstance(data, dict):
        return None
    parts = []
    for question, answer in list(data.items())[:2]:
        if not isinstance(answer, dict):
            continue
        value = answer.get("choice", answer.get("score", answer.get("noul")))
        if value is None:
            continue
        shown = f"{value:.2f}" if isinstance(value, float) else str(value)
        confidence = answer.get("confidence")
        parts.append(f"{question} = {shown}" + (f" ({confidence:.2f})" if isinstance(confidence, int | float) else ""))
    return ", ".join(parts)[:120] or None
MAX_ROUNDS = 10  # a new note can give a thinker of an earlier place new input, so the order runs again


class CatalogError(ValueError):
    pass


# run records that are written by a command, not by a thinker of the catalogue
# per writer: the name of what it reads, and the kinds it writes. A view draws the name as a first input.
EXTERNAL_SOURCES = {"ask.cli": ("question of a user", ("question",))}
EXTERNAL_WRITERS = set(EXTERNAL_SOURCES)
ROUNDS_KEPT = 200  # rounds the board remembers, for the cost of each one
# checky watch tries a run that a stop or an error ended again after this time, not in every round of 60 s.
# A run that only misses refused answers waits for new input (docs/adr/0297).
RETRY_SECONDS = 600


def discover() -> list[Thinker]:
    """One instance of every Thinker subclass in the package ``checky.thinkers``."""
    import checky.thinkers as package

    found: dict[str, Thinker] = {}
    for info in sorted(pkgutil.iter_modules(package.__path__), key=lambda i: i.name):
        module = importlib.import_module(f"checky.thinkers.{info.name}")
        for value in vars(module).values():
            if isinstance(value, type) and issubclass(value, Thinker) and value is not Thinker and value.id:
                if value.__module__ != module.__name__:
                    continue
                if value.id in found:
                    raise CatalogError(f"thinker id {value.id} defined twice")
                found[value.id] = value()
    return [found[k] for k in sorted(found)]


def check_catalog(thinkers: list[Thinker], strict: bool = True,
                  dropped: list[str] | None = None) -> list[Thinker]:
    """Validate the manifests and return the thinkers in run order. Raises on a cycle.

    strict: a thinker that needs a kind nobody writes is an error. Not strict: such a thinker is
    left out (and named in ``dropped``), together with every thinker that then lacks an input.
    A partial catalogue, for example an early build stage, still runs that way.
    """
    if not strict:
        thinkers = list(thinkers)
        while True:
            written = {kind for t in thinkers for kind in t.produces}
            missing = [t for t in thinkers if any(not c.optional and c.kind not in written for c in t.consumes)]
            if not missing:
                break
            if dropped is not None:
                dropped.extend(t.id for t in missing)
            thinkers = [t for t in thinkers if t not in missing]
    producers: dict[str, list[str]] = {}
    for t in thinkers:
        if t.type not in THINKER_TYPES or t.frame not in FRAME_TYPES:
            raise CatalogError(f"{t.id}: unknown type or frame")
        for kind in t.produces:
            if kind_registry.get(kind) is None:
                raise CatalogError(f"{t.id} produces unknown kind {kind}")
            producers.setdefault(kind, []).append(t.id)
    by_id = {t.id: t for t in thinkers}
    edges: dict[str, set[str]] = {t.id: set() for t in thinkers}
    indegree = {t.id: 0 for t in thinkers}
    for t in thinkers:
        for c in t.consumes:
            if kind_registry.get(c.kind) is None:
                raise CatalogError(f"{t.id} consumes unknown kind {c.kind}")
            if c.scope not in SCOPES or (c.scope == "own" and t.frame == "repo") or (
                    c.scope == "history" and t.frame != "snapshot"):
                raise CatalogError(f"{t.id}: scope {c.scope} of {c.kind} does not fit the frame {t.frame}")
            if c.kind not in producers and not c.optional:
                raise CatalogError(f"{t.id} needs kind {c.kind}, but no thinker writes it")
            for p in producers.get(c.kind, []):
                if p != t.id and t.id not in edges[p]:
                    edges[p].add(t.id)
                    indegree[t.id] += 1
    order: list[Thinker] = []
    ready = sorted(i for i, d in indegree.items() if d == 0)
    while ready:
        current = ready.pop(0)
        order.append(by_id[current])
        for nxt in sorted(edges[current]):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                ready.append(nxt)
        ready.sort()
    if len(order) != len(thinkers):
        stuck = sorted(i for i, d in indegree.items() if d > 0)
        raise CatalogError(f"the note kinds form a cycle between: {', '.join(stuck)}")
    return order


def resolve_frames(repo: RepoConfig, git: GitRepo) -> list[Frame]:
    """The repo frame, one frame per configured snapshot (by date), and the pairs between them.

    Three sorts of snapshot: named ones, light ones at every quarter start, and relative ones that are counted
    back from the head commit (docs/adr/0251)."""
    frames = [Frame("repo", "repo", "repo")]
    snaps: list[Frame] = []
    head: Frame | None = None  # the first snapshot that names a ref or nothing: relative ones count back from it
    for snap in repo.snapshots:
        if snap.commit:
            sha = git.rev_parse(snap.commit)
        elif snap.before:
            sha = git.commit_before(snap.before, repo.default_ref)
        elif snap.days_before_head is not None:
            continue  # resolved below, after the head and the quarter starts
        else:
            sha = git.rev_parse(snap.ref or repo.default_ref)
        snaps.append(Frame("snapshot", f"snap:{sha[:12]}", snap.label, commit=sha, date=git.commit_date(sha),
                           key_frame=snap.key))
        if head is None and not snap.commit and not snap.before:
            head = snaps[-1]
    if repo.quarterly_since and snaps:
        # light snapshots at every quarter start: enough for metrics and drift over time
        taken = {f.commit for f in snaps}
        last = max(f.date or "" for f in snaps)[:10]
        year, month = int(repo.quarterly_since[:4]), int(repo.quarterly_since[5:7])
        month = ((month - 1) // 3) * 3 + 1
        while f"{year:04d}-{month:02d}-01" <= last:
            day = f"{year:04d}-{month:02d}-01"
            try:
                sha = git.commit_before(day, repo.default_ref)
            except ValueError:
                sha = ""
            if sha and sha not in taken:
                taken.add(sha)
                snaps.append(Frame("snapshot", f"snap:{sha[:12]}", f"{year:04d}-{month:02d}", commit=sha,
                                   date=git.commit_date(sha), key_frame=False))
            month += 3
            if month > 12:
                year, month = year + 1, 1
    # Relative snapshots: the last commit before 00:00 UTC of a day counted back from the UTC day of the head
    # commit. They are resolved on the head commit, not on default_ref, and they move when the head moves.
    relative = [(s.days_before_head, s.label, s.key) for s in repo.snapshots
                if s.days_before_head is not None and not s.commit and not s.before]
    if head is not None and head.date and (relative or repo.daily_light):
        head_day = date.fromisoformat(head.date[:10])
        taken = {f.commit for f in snaps}
        # then one light snapshot per day before "0 days before the head", oldest first: its label is the day
        # whose end it shows, and for a commit that stays the last one over several days the first of them
        daily = [(n, (head_day - timedelta(days=n + 1)).isoformat(), False) for n in range(repo.daily_light, 0, -1)]
        for position, (days, label, key) in enumerate(relative + daily):
            try:
                sha = git.commit_before((head_day - timedelta(days=days)).isoformat(), head.commit)
            except ValueError:
                continue  # the history does not reach that far back
            if position >= len(relative) and sha in taken:
                continue  # a day without a commit of its own: that commit is a snapshot already
            taken.add(sha)
            snaps.append(Frame("snapshot", f"snap:{sha[:12]}", label, commit=sha, date=git.commit_date(sha),
                               key_frame=key, relative=True))
    # by date. Two snapshots of the same moment keep the order of the repo file, so "before" stays before
    # "after" whatever their labels are (the sort is stable, quarterly snapshots come after the named ones).
    snaps.sort(key=lambda f: f.date or "")
    frames.extend(snaps)
    by_label = {f.label: f for f in snaps}
    pairs: list[tuple[Frame, Frame, bool]] = []
    for names in repo.compare:  # the comparisons a reader asks for, for example before and after the cutoff
        if len(names) == 2 and names[0] in by_label and names[1] in by_label:
            pairs.append((by_label[names[0]], by_label[names[1]], True))
    # and every step in between, for drift over time. A relative snapshot is no step: daily steps would change
    # what counts as a usual step. It has pairs only through "compare".
    steps = [f for f in snaps if not f.relative]
    for a, b in zip(steps, steps[1:], strict=False):
        pairs.append((a, b, a.key_frame and b.key_frame and len(steps) == 2))
    seen: set[str] = set()
    for a, b, key in pairs:
        frame_key = f"pair:{a.commit[:12]}..{b.commit[:12]}"
        if a.commit == b.commit or frame_key in seen:
            continue
        seen.add(frame_key)
        frames.append(
            Frame("pair", frame_key, f"{a.label}..{b.label}", commit=b.commit, date=b.date, commit_from=a.commit,
                  date_from=a.date, label_from=a.label, label_to=b.label, key_frame=key)
        )
    return frames


def visible_frames(frame: Frame, frames: list[Frame]) -> list[str] | None:
    """Frame keys whose notes a run in ``frame`` may read. None means all."""
    if frame.type == "repo":
        return None
    if frame.type == "snapshot":
        return ["repo", frame.key] + [f.key for f in frames if f.type == "pair" and f.commit == frame.commit]
    return ["repo", frame.key, f"snap:{frame.commit_from[:12]}", f"snap:{frame.commit[:12]}"]


def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Runner:
    def __init__(self, repo: RepoConfig, board: Board, *, gateway: ModelGateway | None = None,
                 thinkers: list[Thinker] | None = None, max_stage: int = 5, only: set[str] | None = None,
                 log: Callable[[str], None] = print, use_recorded_frames: bool = False,
                 settings: dict[str, Any] | None = None, source: str = "run", status: StatusFile | None = None,
                 retry_after: dict[str, float] | None = None):
        # source: the command that started this round (run, watch, ask, review). status: where a reader
        # follows the round while it runs, None for no such file.
        self.source, self.status = source, status
        # run id -> the time.monotonic() value before which an unfinished run is not tried again. None: every
        # invocation tries it once, as checky run does.
        self.retry_after = retry_after
        self.held_back: set[str] = set()  # thinkers with a run that waits for its retry time in this round
        self._where: dict[str, int] = {}  # which step of the round is under way
        self.repo, self.board, self.log = repo, board, log
        self.git = GitRepo(repo.repo_path(), check=not use_recorded_frames)
        self.gateway = gateway or build_gateway()
        self.gate = WriteGate(board)
        self.dropped: list[str] = []
        self.order = check_catalog(thinkers if thinkers is not None else discover(), strict=False,
                                   dropped=self.dropped)
        if self.dropped:
            log(f"left out, an input kind has no writer: {', '.join(sorted(set(self.dropped)))}")
        self.active = [t for t in self.order if t.stage <= max_stage and (only is None or t.id in only)]
        self.use_recorded_frames = use_recorded_frames
        self.frames = ([Frame.from_json(f) for f in board.get_meta("frames")]
                       if use_recorded_frames else resolve_frames(repo, self.git))
        self.settings: dict[str, Any] = {"ranking": load_ranking(repo), **(settings or {})}
        self.report: list[dict[str, Any]] = []
        self._ancestors: dict[str, set[str]] = {}  # snapshot commit -> its commits since history_since
        self.run_ids: list[str] = []  # the runs this round started, for a round of a question
        self.changed = False  # a shown run was executed, selected again or retired: the export is out of date
        self.settled = True  # False: the rounds ran out while thinkers still had new input

    def run(self) -> list[dict[str, Any]]:
        """Run until no thinker has a new input set. Returns one report line per executed run."""
        started = now_iso()
        log.info("%s: round started by %s, %d thinkers, %d frames, models %s", self.repo.name, self.source,
                 len(self.active), len(self.frames), self.gateway.mode)
        self._say(state="running", phase=None, detail=None, error=None, events=[], failed=0, source=self.source,
                  round_started_at=started, finished_at=None, round=1, step=0, steps=0, ran=0, cost_usd=0.0,
                  current=None, budget=budget_state())
        try:
            if self.status is not None:
                with self.status.alive():
                    report = self._round()
            else:
                report = self._round()
        except BaseException as err:  # the reader must see that the round broke, and why
            log.exception("%s: round by %s broke", self.repo.name, self.source)
            if self.status is not None:
                self.status.fail(f"{type(err).__name__}: {err}".splitlines()[0][:400] if str(err) else type(err).__name__)
            raise
        finally:  # also after an interrupt: a reader must not take a dead round for a running one
            for thinker in self.order:
                thinker.after_round()
            if self.report:
                # the board remembers the rounds that ran something, so a view can say what each one cost
                rounds = self.board.get_meta("rounds") or []
                entry = {"id": started, "source": self.source, "started_at": started, "finished_at": now_iso()}
                if self.source == "ask":  # it takes no lock and overlaps other rounds: it names its runs (0290)
                    entry["runs"] = self.run_ids
                self.board.set_meta("rounds", [*rounds[-(ROUNDS_KEPT - 1):], entry])
            log.info("%s: round by %s ended, %d runs, %d not done, %.4f USD", self.repo.name, self.source,
                     len(self.report), sum(r["status"] != "done" for r in self.report),
                     sum(r["cost_usd"] for r in self.report))
            if self.status is None or self.status.state.get("state") != "failed":
                self._say(state="idle", current=None, finished_at=now_iso(), budget=budget_state())
        return report

    def _say(self, **fields: Any) -> None:
        if self.status is not None:
            self.status.write(**fields)

    def _round(self) -> list[dict[str, Any]]:
        attempted: set[str] = set()
        thinkers = sorted({t.id for t in self.order} | EXTERNAL_WRITERS)
        if not self.use_recorded_frames:
            # Only the runs of the frames and thinkers of this analysis are current. The runner reads the board
            # that way from now on. Every other reader keeps the state of the last complete round until this
            # one has ended: a round that moves the head would show a head without findings for its whole length,
            # and one that is stopped would leave the board like that (docs/adr/0316).
            # A thinker that was left out because an input kind lost its writer is not live: its old output must go.
            self.board.look_ahead([f.key for f in self.frames], thinkers)
        else:
            # A command runs a thinker the last analysis did not have (answer.agent, or feed.reviews on a board
            # that is older than it): its output is current from now on.
            recorded = self.board.get_meta("thinkers")
            missing = sorted({t.id for t in self.active} - set(recorded or []))
            if recorded and missing:
                self.board.set_meta("thinkers", [*recorded, *missing])
        steps = [(thinker, frame) for thinker in self.active for frame in self.frames
                 if frame.type == thinker.frame and (frame.key_frame or thinker.detail == "all")]
        for round_ in range(MAX_ROUNDS):
            executed, before = 0, len(self.report)
            for step, (thinker, frame) in enumerate(steps, 1):
                self._where = {"round": round_ + 1, "step": step, "steps": len(steps)}
                executed += self._maybe_run(thinker, frame, attempted)
            if executed == 0:
                break
        else:
            # the last round still ran something: later thinkers may not have seen that output yet
            self.settled = False
            last = sorted({line["thinker"] for line in self.report[before:]})
            self.log(f"not settled after {MAX_ROUNDS} rounds, the last one still ran: {', '.join(last) or 'reused runs'}."
                     " Run again.")
        if not self.use_recorded_frames:
            # The board remembers the frames and thinkers of this analysis, and the export describes these frames.
            # "--only" and "--max-stage" do not hide the other thinkers.
            with self.board.transaction():
                self.board.set_meta("frames", [f.to_json() for f in self.frames])
                self.board.set_meta("thinkers", thinkers)
        self._follow_reviews()
        self.git.close()
        return self.report

    def _follow_reviews(self) -> None:
        """Remember that this run took every verdict on the board into account: all thinkers behind the
        reviews were part of it and none of them stopped early or waited for their retry time. ``checky review``
        shows a verdict at once and leaves the rest to such a run (docs/adr/0270, 0297)."""
        behind = affected(self.order)
        if not behind or not behind <= {t.id for t in self.active} or behind & self.held_back:
            return
        if any(line["thinker"] in behind and line["status"] not in ("done", "retired") for line in self.report):
            return
        self.board.set_meta(FOLLOWED, read_lines(self.board))

    def _record_cap(self, run_id: str) -> None:
        """The cap of findings per detector that a run worked with, kept under the id of the run. The export
        reads it for the runs behind the findings it shows. A run that is selected again because its input
        came back has its own entry. A run that is skipped for an unchanged input gets the configured cap:
        the cap is part of that input (docs/adr/0224)."""
        cap = self.repo.limit("max_candidates_per_detector", 40)
        runs = dict((self.board.get_meta("limits") or {}).get("runs") or {})
        if runs.get(run_id) == cap:
            return  # nothing to record: an idle round writes no meta and keeps the cache of current ids
        runs[run_id] = cap
        self.board.set_meta("limits", {"runs": runs})

    def _gather(self, thinker: Thinker, frame: Frame) -> tuple[LazyInputs, list[str]] | None:
        """The input notes of a run and the ids of its input set. Only the ids are read here: the notes of a kind
        the thinker reads are decoded when the fingerprint or the run first asks for them."""
        visible = visible_frames(frame, self.frames)
        read: dict[str, list[str]] = {}
        ids: dict[str, list[str]] = {}
        for c in thinker.consumes:
            ids[c.kind] = self._input_ids(c, frame, visible)
            if c.read:
                read[c.kind] = ids[c.kind]
            if not ids[c.kind] and not c.optional:
                return None
        return LazyInputs(self.board, read), sorted(i for found in ids.values() for i in found)

    def _input_ids(self, c: Consumes, frame: Frame, visible: list[str] | None) -> list[str]:
        if c.scope == "own":
            commits = {frame.commit, frame.commit_from} - {None, ""}
            return [i for i, _at, commit in self.board.note_keys(c.kind, visible, payload_key="commit")
                    if commit in commits]
        if c.scope == "history":
            # A commit note is left out only when it is authored after the snapshot's commit date and is no
            # ancestor of the snapshot commit. A later commit can still be an ancestor (an author date set
            # ahead, a clock that was wrong), so the date alone would not do. A note without a commit subject
            # stays in. Why such a commit cannot change what its consumer writes is the consumer's argument,
            # stated where it declares the scope (history_churn.py).
            rows = self.board.note_keys(c.kind, visible, subject_type="commit")
            later = any(at > frame.date and commit for _id, at, commit in rows)
            ancestors = self._ancestors_of(frame.commit) if later else set()
            return list(dict.fromkeys(i for i, at, commit in rows
                                      if at <= frame.date or commit is None or commit in ancestors))
        return self.board.note_ids(c.kind, frames=visible)

    def _ancestors_of(self, commit: str) -> set[str]:
        """The same set history.churn walks with: a snapshot commit and its ancestors since history_since."""
        if commit not in self._ancestors:
            self._ancestors[commit] = self.git.history_ancestors(commit, self.repo.history_since)
        return self._ancestors[commit]

    def _retire(self, thinker: Thinker, frame: Frame, attempted: set[str]) -> int:
        """A required input is gone. What the thinker wrote for this frame before must not stay current:
        record a completed run without output, so its earlier notes drop out of every view."""
        current = self.board.current_run(thinker.id, frame.key)
        if not current or not (current["output_ids"] or self.board.run_has_relations(current["id"])):
            return 0
        input_hash = content_hash({"thinker": thinker.id, "version": thinker.version, "frame": frame.key,
                                   "inputs": None}, 32)
        run_id = "r_" + content_hash([thinker.id, thinker.version, frame.key, input_hash])
        if run_id in attempted:
            return 0
        attempted.add(run_id)
        if self.board.find_done_run(thinker.id, thinker.version, frame.key, input_hash):
            self.board.select_run(run_id)
        else:
            started = now_iso()
            self.board.start_run({"id": run_id, "thinker": thinker.id, "version": thinker.version,
                                  "type": thinker.type, "frame": frame.to_json(), "frame_key": frame.key,
                                  "input_hash": input_hash, "input_count": 0, "started_at": started})
            self.run_ids.append(run_id)
            self.board.finish_run(run_id, status="done", finished_at=started, error="a required input is gone")
        self.log(f"{thinker.id:22} {frame.label:14} retired: a required input is gone")
        self.changed = True
        return 1

    def _maybe_run(self, thinker: Thinker, frame: Frame, attempted: set[str]) -> int:
        gathered = self._gather(thinker, frame)
        if gathered is None:
            return self._retire(thinker, frame, attempted)
        inputs, input_ids = gathered
        ctx = RunContext(thinker=thinker, repo=self.repo, frame=frame, frames=self.frames, git=self.git,
                         board=self.board, gate=self.gate, gateway=self.gateway, inputs=inputs,
                         settings=self.settings, log=self.log)
        # the mode and the models this thinker would get: another model for another thinker is no new input
        models = self.gateway.identity_for(thinker.id) if thinker.type in MODEL_TYPES else None
        input_hash = content_hash(
            {"thinker": thinker.id, "version": thinker.version, "frame": frame.key, "inputs": input_ids,
             "fingerprint": thinker.fingerprint(ctx), "models": models,
             "code": source_hash(type(thinker).__module__)}, 32)
        run_id = "r_" + content_hash([thinker.id, thinker.version, frame.key, input_hash])
        if run_id in attempted:
            return 0
        attempted.add(run_id)
        if self.board.find_done_run(thinker.id, thinker.version, frame.key, input_hash):
            # the thinker has seen this input set before: no new run, but that run is the current one again
            if "finding.candidate" in thinker.produces:
                # the cap is part of the input of a thinker that writes findings, so the same input is the
                # same cap: a board that has no entry for this run yet gets one (docs/adr/0224)
                self._record_cap(run_id)
            current = self.board.current_run(thinker.id, frame.key)
            if current and current["id"] != run_id:
                self.board.select_run(run_id)
                self.log(f"{thinker.id:22} {frame.label:14} reused an earlier run for the same input")
                self.changed = True
                return 1
            return 0
        if self.retry_after is not None and time.monotonic() < self.retry_after.get(run_id, 0.0):
            self.held_back.add(thinker.id)  # it has not followed its input: a verdict behind it still waits
            return 0
        started, t0 = now_iso(), time.monotonic()
        self.board.start_run({"id": run_id, "thinker": thinker.id, "version": thinker.version, "type": thinker.type,
                              "frame": frame.to_json(), "frame_key": frame.key, "input_hash": input_hash,
                              "input_count": len(input_ids), "started_at": started, "models": models})
        self.run_ids.append(run_id)
        current = {"thinker": thinker.id, "frame": frame.label, "frame_key": frame.key, "started_at": started,
                   "done": None, "total": None, "cost_usd": 0.0}
        self._say(**self._where, current=current)
        log.info("%s %s: run %s started, version %s, %d input notes, models %s", self.repo.name, thinker.id,
                 frame.label, thinker.version, len(input_ids), models or "none")
        if self.status is not None:
            def on_progress(done: int, total: int) -> None:
                current.update(done=done, total=total, cost_usd=round(ctx.cost_usd, 6))
                self.status.write(often=True, current=dict(current))

            ctx.on_progress = on_progress
            calls = {"count": 0}

            def on_call(kind: str, result: Any, seconds: float) -> None:
                # every model answer shows on the page: a decision model answers in a fraction of a second,
                # thousands of times, and without this its card looked as if nothing happened
                calls["count"] += 1
                current.update(calls=calls["count"], cost_usd=round(ctx.cost_usd, 6),
                               last_call={"kind": kind, "model": result.model, "seconds": round(seconds, 2),
                                          "tokens": result.input_tokens + result.output_tokens,
                                          "answer": answer_line(result.data) if kind == "decision_model" else None})
                self.status.write(often=True, current=dict(current))

            ctx.on_call = on_call
        status, error = "done", None
        stop: BaseException | None = None
        try:
            with time_limit(timeout_of(thinker), thinker.id):
                thinker.run(ctx)
        except ThinkerTimeout as err:
            # A run that hangs or works far too long must not hold every thinker after it. A deterministic
            # thinker ends as failed, what it emitted is dropped, and the next round tries again. A model thinker
            # keeps what it has, as after a stop by a signal: its output is complete at every model call and was
            # paid for. Dropped, a run that needs longer than its limit would start from nothing in every round
            # and never get through (tone.comment with 6,400 comments, docs/adr/0345).
            produced = thinker.type in MODEL_TYPES and bool(ctx.notes or ctx.kept or ctx.relations)
            status, error = "partial" if produced else "failed", f"stopped: {err}"
            log.error("%s %s: run %s %s", self.repo.name, thinker.id, frame.label, err)
        except (ModelUnavailable, BudgetExceeded) as err:
            # The models stopped the run. What the thinker emitted and kept before that still counts:
            # the run is partial. A run that got nowhere is skipped, and the earlier output stays.
            produced = bool(ctx.notes or ctx.kept or ctx.relations)
            status = "partial" if produced else "skipped"
            error = f"stopped early: {err}" if produced or isinstance(err, BudgetExceeded) else str(err)
        except Exception as err:  # a failing thinker must not stop the others
            status, error = "failed", f"{type(err).__name__}: {err}\n{traceback.format_exc(limit=6)}"
            log.exception("%s %s: run %s failed", self.repo.name, thinker.id, frame.label)
        except (SystemExit, KeyboardInterrupt) as err:
            # A stop by a signal (docker stop, the dashboard stopping a question) or Ctrl+C. A model thinker's
            # output is complete at every model call (docs/thinkers.md) and was paid for: it is submitted like a
            # stop by the models, and the next run asks only for the rest. A deterministic thinker gives no such
            # promise and costs nothing to run again, so its run is skipped and its earlier output stays.
            stop = err
            produced = thinker.type in MODEL_TYPES and bool(ctx.notes or ctx.kept or ctx.relations)
            status = "partial" if produced else "skipped"
            error = f"stopped by a signal ({type(err).__name__})"
        accepted: list[Note] = []
        rejected = list(ctx.rejected)
        shown = status in ("done", "partial")
        if shown:
            result = self.gate.submit(run_id=run_id, thinker_id=thinker.id, thinker_type=thinker.type,
                                      thinker_level=thinker.level, frame_key=frame.key, recorded_at=started,
                                      notes=ctx.notes, relations=ctx.relations, packs=ctx.packs)
            accepted, rejected = result.accepted, rejected + result.rejected
        if shown and ctx.kept:
            self.board.carry_relations(sorted(ctx.kept), thinker.id, frame.key, run_id)
        if status == "failed" or rejected:
            ctx.models.forget()  # a kept answer must not bring the same failure or refusal back
        if status == "done" and rejected and thinker.type in MODEL_TYPES:
            # A refused answer or note is missing from the output. The input set is not processed:
            # the next invocation runs the thinker again, and it asks only for what is missing.
            status = "partial"
        self.board.finish_run(
            run_id, status=status, finished_at=now_iso(), input_tokens=ctx.input_tokens,
            output_tokens=ctx.output_tokens, cost_usd=round(ctx.cost_usd, 6),
            model=",".join(sorted(ctx.models_used)) or None,
            output_ids=sorted({n.id for n in accepted} | (set(ctx.kept) if shown else set())),
            rejected=[r.to_json() for r in rejected], error=error)
        if shown:
            # a skipped or failed run changes nothing a view shows: the earlier output stays current
            self.changed = True
        if shown and "finding.candidate" in thinker.produces:
            self._record_cap(run_id)
        if self.retry_after is not None:
            if status == "done":
                self.retry_after.pop(run_id, None)
            elif status == "partial" and error is None:
                self.retry_after[run_id] = math.inf  # only refused answers: ask again when the input changes
            else:
                self.retry_after[run_id] = time.monotonic() + RETRY_SECONDS
        line = {"thinker": thinker.id, "frame": frame.label, "status": status, "notes": len(accepted) + len(ctx.kept),
                "rejected": len(rejected), "seconds": round(time.monotonic() - t0, 2),
                "input_tokens": ctx.input_tokens, "output_tokens": ctx.output_tokens,
                "cost_usd": round(ctx.cost_usd, 6), "error": error}
        self.report.append(line)
        if self.status is not None:
            self.status.event(
                {"thinker": thinker.id, "frame": frame.label, "frame_key": frame.key, "status": status,
                 "seconds": line["seconds"], "cost_usd": line["cost_usd"], "notes": line["notes"],
                 "rejected": line["rejected"], "error": error.splitlines()[0][:300] if error else None,
                 "ended_at": now_iso()},
                current=None, ran=len(self.report), cost_usd=round(sum(r["cost_usd"] for r in self.report), 6),
                failed=sum(r["status"] != "done" for r in self.report),
                last={"thinker": thinker.id, "frame": frame.label, "frame_key": frame.key, "status": status},
                budget=budget_state())
        tail = f" ({error.splitlines()[0]})" if error else ""
        log.log(logging.INFO if status == "done" else logging.WARNING,
                "%s %s: run %s %s in %.2fs, %d notes, %d rejected, %d+%d tokens, %.4f USD%s", self.repo.name,
                thinker.id, frame.label, status, line["seconds"], line["notes"], len(rejected), ctx.input_tokens,
                ctx.output_tokens, ctx.cost_usd, tail)
        for item in rejected[:20]:
            log.info("%s %s: the gate refused %s %s: %s", self.repo.name, thinker.id, item.kind or item.what,
                     item.summary[:80], item.reason)
        self.log(f"{thinker.id:22} {frame.label:14} {status:8} {len(accepted):6} notes "
                 f"{len(rejected):3} rejected {line['seconds']:8.2f}s{tail}")
        if stop is not None:
            raise stop
        return 1
