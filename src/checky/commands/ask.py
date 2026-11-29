"""``checky ask <repo> <text>``: put a question on the board and print the answer.

The dashboard calls this command with ``--json`` and renders the answer. The question is a
note like every other. It goes through the write gate, under a run of its own, so the board
records who wrote it. Then the runner runs answer.agent for this question.

A question never waits for the analysis (docs/adr/0290). It does not take the board lock that
run, export, review and watch share: it writes through short SQLite transactions beside them, and
several questions run at once. It writes the export only when that lock is free, because an export
in the middle of a round would show half an analysis, and only after it has printed the answer, so the
asker does not wait for the export (docs/adr/0299).

``--context`` is what the user sees on the page the question comes from: up to 4000 characters of text
beside the question (docs/adr/0300). It is stored with the question note and goes to answer.agent.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

import typer

from checky.board.gate import WriteGate
from checky.board.lock import board_in_use, board_lock_if_free
from checky.board.model import Frame, Note, content_hash, subject
from checky.board.store import Board, BoardOutdated
from checky.config import RepoConfig, board_path, load_repo
from checky.export import export_board
from checky.llm.gateway import ModelUnavailable, build_gateway
from checky.runner.runner import CatalogError, Runner, discover, now_iso
from checky.thinkers.answer_agent import OWN_QUESTION
from checky.views import run_query

ASK_THINKER = "ask.cli"
AS_OF = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}Z)?$")
ASK_VERSION = "1.0.0"
NO_ANALYSIS = 3
AGENT = "answer.agent"
CONTEXT_LIMIT = 4000  # the page as text; the question itself keeps its own limit of the dashboard
_CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]+")  # every control character but the newline


def clean_context(context: str) -> str:
    """The page context as it is stored: without control characters, its lines kept, at most 4000 characters."""
    return _CONTROL.sub(" ", context).strip()[:CONTEXT_LIMIT].rstrip()


def write_question(cfg: RepoConfig, board: Board, text: str, *, persona: str = "", scope: str = "",
                   as_of: str | None = None, saved: bool = False, owner: str = "",
                   context: str = "") -> tuple[Note | None, str | None]:
    """Write the question through the gate and record the run. Returns (note, reason it was refused).

    Current notes are the output of the last run per thinker. So each run of ``ask.cli`` keeps the
    typed questions of the run before it: its output is the earlier questions plus the new one. One
    transaction holds that step together, so two questions asked at once both stay current.
    """
    with board.transaction():
        return _write_question(cfg, board, text, persona=persona, scope=scope, as_of=as_of, saved=saved,
                               owner=owner, context=clean_context(context))


def _write_question(cfg: RepoConfig, board: Board, text: str, *, persona: str, scope: str, as_of: str | None,
                    saved: bool, owner: str, context: str) -> tuple[Note | None, str | None]:
    now = now_iso()  # a question is an event: it happens when it is asked
    payload = {"text": text, "persona": persona, "scope": scope, "as_of": as_of, "intent": "question", "saved": saved}
    if owner:  # the login of the public dashboard that asked it (docs/adr/0228)
        payload["owner"] = owner
    if context:  # only when given: a question without it keeps the payload, and so the id, it always had
        payload["context"] = context
    about = ([subject("persona", persona)] if persona else []) + [subject("repo", cfg.name)]
    note = Note(kind="question", summary=f"Question: {text}", subject=about, payload=payload, valid_from=now)
    frame = Frame("repo", "repo", "repo")
    input_hash = content_hash({"thinker": ASK_THINKER, "payload": payload, "at": now}, 32)
    before = board.current_run(ASK_THINKER, frame.key)  # read before this run is recorded
    earlier = before["output_ids"] if before else []
    run_id = board.start_run({"id": "r_" + content_hash([ASK_THINKER, ASK_VERSION, frame.key, input_hash]),
                              "thinker": ASK_THINKER, "version": ASK_VERSION, "type": "feeder",
                              "frame": frame.to_json(), "frame_key": frame.key, "input_hash": input_hash,
                              "input_count": 0, "started_at": now})
    result = WriteGate(board).submit(run_id=run_id, thinker_id=ASK_THINKER, thinker_type="feeder", thinker_level=0,
                                     frame_key=frame.key, recorded_at=now, notes=[note], relations=[])
    board.finish_run(run_id, status="done", finished_at=now_iso(), outputs=[n.id for n in result.accepted],
                     kept=earlier, rejected=[r.to_json() for r in result.rejected])
    if not result.accepted:
        return None, result.rejected[0].reason
    return result.accepted[0], None


def ask(cfg: RepoConfig, board: Board, text: str, *, persona: str = "", scope: str = "", as_of: str | None = None,
        saved: bool = False, llm: str | None = None, owner: str = "",
        context: str = "") -> tuple[dict[str, Any], list[Frame]]:
    """Write the question, run answer.agent, and collect what the dashboard needs. Returns (result, frames)."""
    out: dict[str, Any] = {"question": None, "answer": None, "notes": [], "relations": [], "error": None,
                           "usage": {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}}
    question, refused = write_question(cfg, board, text, persona=persona, scope=scope, as_of=as_of, saved=saved,
                                       owner=owner, context=context)
    if question is None:
        out["error"] = f"the question was refused: {refused}"
        return out, []
    out["question"] = question.to_json()
    try:
        # Only this question: other open questions belong to their own commands or to the analysis. The runner
        # runs the agent a second time after the answer, without a model, to take over the answers that other
        # questions got meanwhile.
        runner = Runner(cfg, board, gateway=build_gateway(llm), thinkers=discover(), only={AGENT},
                        log=lambda _line: None, use_recorded_frames=True, settings={OWN_QUESTION: question.id},
                        source="ask")
    except (CatalogError, ModelUnavailable, FileNotFoundError) as err:
        out["error"] = str(err)
        return out, []
    lines = [line for line in runner.run() if line["thinker"] == AGENT]
    for key in out["usage"]:
        out["usage"][key] = round(sum(line[key] for line in lines), 6)
    current = board.current_note_ids()
    written = [n for n in board.get_many(r.src for r in board.incoming(question.id, "answers", current_only=False))
               if n.thinker == AGENT]
    # The current answer. When a run for another question became current just now without it, the answer is
    # still this one: the next run of the agent takes it over.
    answers = [n for n in written if n.id in current] or written
    if not answers:
        out["error"] = _why_no_answer(board, lines)
        return out, runner.frames
    answer = answers[-1]
    relations = board.outgoing(answer.id, current_only=answer.id in current)
    out["answer"] = answer.to_json()
    if answer.payload.get("error"):  # the note that remembers a question without an answer (docs/adr/0182)
        out["error"] = answer.payload["error"]
    out["notes"] = [n.to_json() for n in board.get_many(r.dst for r in relations if r.type == "relates_to")]
    out["relations"] = [r.to_json() for r in relations]
    return out, runner.frames


def _why_no_answer(board: Board, lines: list[dict[str, Any]]) -> str:
    if not lines:
        return f"{AGENT} did not run"
    failed = [line for line in lines if line["error"]]
    if failed:
        return f"{AGENT} {failed[-1]['status']}: {failed[-1]['error'].splitlines()[0]}"
    rejected = [r for run in board.runs(outputs=False) if run["thinker"] == AGENT for r in run["rejected"]]
    return rejected[-1]["reason"] if rejected else f"{AGENT} wrote no answer"


def _print_text(board: Board, out: dict[str, Any], frames: list[Frame]) -> None:
    typer.echo(f"Question: {out['question']['payload']['text']}" if out["question"] else "No question.")
    if out["answer"] is None or out["error"]:
        typer.echo(f"No answer: {out['error']}")
        return
    answer = out["answer"]["payload"]
    summaries = {n["id"]: n["summary"] for n in out["notes"]}
    typer.echo(f"Answer: {answer['title']} (persona {answer['persona']}, intent {answer['intent']}, {answer['model']})")
    for number, block in enumerate(answer["blocks"], 1):
        typer.echo(f"{number}. {block['component']}")
        if "text" in block:
            typer.echo(f"   {block['text']}")
        if "query" in block:
            query = block["query"]
            typer.echo(f"   {len(run_query(board, query, frames))} notes of {query['kind']} {query.get('where', '')}".rstrip())
        for note_id in block.get("notes", []) + ([block["note"]] if "note" in block else []):
            typer.echo(f"   - {summaries.get(note_id, note_id)}")
    usage = out["usage"]
    typer.echo(f"tokens in {usage['input_tokens']} out {usage['output_tokens']}, cost {usage['cost_usd']:.4f} USD")


def _require_analysis(cfg: RepoConfig, path: Path) -> None:
    try:
        with closing(Board(path, read_only=True)) as board:
            repo = board.get_meta("repo")
            # Boards written before the repo was recorded in meta identify it in their feeder notes.
            same_repo = repo == cfg.name if repo is not None else any(
                board.notes(kind, subject=("repo", cfg.name)) for kind in ("repo.snapshot", "module.map")
            )
            current = board.current_run_ids()
            analysed = any(r["id"] in current and r["thinker"] != ASK_THINKER for r in board.runs(outputs=False))
            if same_repo and board.get_meta("frames") and analysed:
                return
    except (sqlite3.Error, BoardOutdated, ValueError):
        pass
    typer.echo(f"No completed analysis for {cfg.name} at {path}. Run checky run for this repository first.", err=True)
    raise typer.Exit(NO_ANALYSIS)


def register(app: typer.Typer) -> None:
    @app.command("ask")
    def ask_command(
        repo: str = typer.Argument(..., help="Name of a file in config/repos, or a path to a YAML file."),
        text: str = typer.Argument(..., help="The question."),
        persona: str | None = typer.Option(None, help="cto | engineer. Default: answer.agent decides."),
        scope: str = typer.Option("", help='Limit the answer to one subject, for example "module:exam".'),
        as_of: str | None = typer.Option(None, help="Answer as of this date (ISO). Default: the newest notes."),
        save: bool = typer.Option(False, "--save", help="Mark the question as a saved question."),
        as_json: bool = typer.Option(False, "--json", help="Print one JSON object and nothing else."),
        llm: str | None = typer.Option(None, help="off | fake | live. Default: live when a key is set, else off."),
        board: Path | None = typer.Option(None, help="Board file. Default: <data dir>/boards/<repo>.sqlite"),
        export: bool = typer.Option(True, help="Write results/<repo>/ again, so a reload shows the answer. Skipped "
                                    "while another command works on the board: it writes the export itself."),
        owner: str = typer.Option("", help="Login id of the public dashboard that asks; stored with the question."),
        context: str = typer.Option("", help="What the user sees on the page the question comes from, as text. "
                                    "Stored with the question; longer than 4000 characters is cut."),
    ) -> None:
        """Ask a question about a repository. The answer is a view built from notes on the board."""
        cfg = load_repo(repo)
        known = sorted(p["persona_id"] for p in cfg.personas)
        if persona and persona not in known:
            raise typer.BadParameter(f"unknown persona {persona}, known: {', '.join(known)}")
        if not text.strip():
            raise typer.BadParameter("the question is empty")
        if as_of is not None:
            try:
                if not AS_OF.fullmatch(as_of):
                    raise ValueError(as_of)
                datetime.fromisoformat(as_of)
            except ValueError as err:
                raise typer.BadParameter("--as-of must be a valid date, YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ") from err
        path = board or board_path(cfg.name)
        if not path.exists():  # before anything is written: a missing board must not get even a lock file
            _require_analysis(cfg, path)
        # Shared until the board is closed: a rebuild or a restore waits before it moves the files (docs/adr/0290).
        with board_in_use(path) as usable:
            if not usable:
                typer.echo(f"No completed analysis for {cfg.name} at {path} right now: its board is being set aside "
                           "or put back.", err=True)
                raise typer.Exit(NO_ANALYSIS)
            _require_analysis(cfg, path)
            with closing(Board(path)) as store:
                out, frames = ask(cfg, store, " ".join(text.split()), persona=persona or "", scope=scope,
                                  as_of=as_of, saved=save, llm=llm, owner=owner, context=context)
                # The answer first, then the export: the dashboard shows the answer from this line while the
                # export is written (docs/adr/0299). echo flushes the line.
                if as_json:
                    typer.echo(json.dumps(out, ensure_ascii=False))
                else:
                    _print_text(store, out, frames)
                if export and frames:
                    _export_unless_busy(cfg, store, frames, path)


def _export_unless_busy(cfg: RepoConfig, store: Board, frames: list[Frame], path: Path) -> None:
    """Write results/<repo>/ again when no other command holds the board. A round of run, review or watch may
    be in its middle, with half of the thinkers done, or another question writes the export. A later export
    holds this answer; the next round of the watcher writes one. The question does not wait (docs/adr/0290)."""
    with board_lock_if_free(path) as free:
        if free:
            export_board(cfg, store, frames)
        else:
            typer.echo(f"Export skipped: another command works on {cfg.name} now. checky watch writes the export "
                       f"with its next round, or run checky export {cfg.name}.", err=True)
