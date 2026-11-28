"""``checky review <repo> <adr id>``: record what a human says about a derived decision, and apply it.

The dashboard calls this command with ``--json`` when a reviewer presses a button on a decision. The
command works in three steps, and says after each one where it stands, so a caller need not wait for the
slow part:

1. recorded: the verdict is one more line in the review log of the repository (``checky.reviews``). This
   needs no lock on the board, so it is done at once, also while another command works on the board.
2. applied: ``feed.reviews`` reads the log and ``adr.retro`` freezes or drops the decision, without a model
   call, and the export is written. A reload shows the verdict.
3. done: ``adr.retro`` asks a model about what is still open, the thinkers that depend on decisions follow
   (rules, drift verdicts, judgments, topics), and the export is written again. This can take minutes.

With ``--json`` each step prints one JSON object on a line of its own, with "phase". See docs/adr/0234.
"""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
from typing import Any

import typer

from checky.board.gate import pack_refs
from checky.board.lock import board_lock
from checky.board.store import Board
from checky.commands.ask import _require_analysis
from checky.config import RepoConfig, board_path, load_repo
from checky.export import export_board
from checky.llm.gateway import ModelGateway, ModelUnavailable, build_gateway
from checky.reviews import ACCEPTING, VERDICTS, append_review, read_reviews
from checky.runner.manifest import Thinker
from checky.runner.runner import CatalogError, Runner, discover, now_iso

DRAFT_FIELDS = ("title", "context", "decision", "reason", "alternatives", "consequences", "date", "sources",
                "reason_sources", "model", "changepoint", "change")
SOURCE = "adr.review"
FIRST_STEP = ("feed.reviews", "adr.retro")  # what makes a verdict visible, without a model


class Deferred:
    """A gateway that stands for the real one and answers no call yet.

    The first step of a review must be quick, so it calls no model. It still has to be the same gateway
    for the thinkers: the models are part of the keys by which a thinker finds its earlier notes, and a
    gateway of another mode would make ``adr.retro`` keep none of its drafts. A thinker that needs an
    answer stops there. Its run is partial, and the second step runs it again with the real gateway."""

    def __init__(self, gateway: ModelGateway):
        self._gateway = gateway

    def __getattr__(self, name: str) -> Any:
        return getattr(self._gateway, name)

    def claude(self, **_: Any) -> Any:
        raise ModelUnavailable("no model is asked in the first step of a review")

    def jev(self, **_: Any) -> Any:
        raise ModelUnavailable("no model is asked in the first step of a review")


def affected(thinkers: list[Thinker]) -> set[str]:
    """The thinkers a new review can change: those that read reviews, and those that read what these write."""
    kinds, found = {SOURCE}, {t.id for t in thinkers if SOURCE in t.produces}
    grew = True
    while grew:
        grew = False
        for thinker in thinkers:
            if thinker.id not in found and kinds & {c.kind for c in thinker.consumes}:
                found.add(thinker.id)
                kinds.update(thinker.produces)
                grew = True
    return found


def draft_of(board: Board, adr_id: str, earlier: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, list]] | None:
    """The decision as it stands now, and the references its sources vouch for. None when there is none.

    A decision that was rejected has no note. Its text and references come from the last review of it."""
    last = next((e for e in reversed(earlier) if e["adr_id"] == adr_id and e.get("draft")), None)
    known = (last or {}).get("refs") or {}
    notes = [n for n in board.notes("adr") if n.payload.get("adr_id") == adr_id and n.payload.get("origin") != "documented"]
    if not notes:
        return (last["draft"], known) if last else None
    note = notes[-1]
    draft = {field: note.payload.get(field) for field in DRAFT_FIELDS}
    draft |= {"modules": sorted(s["ref"] for s in note.subject if s["type"] == "module"), "confidence": note.confidence}
    # the text was checked against the whole pack, not only against the notes it lists as sources
    pack = {r.dst for r in board.outgoing(note.id, "derived_from")} | set(draft["sources"] or [])
    refs = pack_refs(board.get_many(sorted(pack)))
    merged = {"prs": sorted({*refs.prs, *known.get("prs", [])}), "issues": sorted({*refs.issues, *known.get("issues", [])}),
              "commits": sorted({*refs.commits, *known.get("commits", [])})}
    return draft, merged


def record(cfg: RepoConfig, board: Board, adr_id: str, verdict: str, reviewer: str, *, comment: str = "",
           reason: str = "", alternatives: str = "") -> str | None:
    """Append the verdict to the review log. Returns why it could not, or None. Reads the board, writes only the log."""
    log = cfg.reviews_path()
    found = draft_of(board, adr_id, read_reviews(log))
    if found is None:
        return f"no derived decision {adr_id} on the board and none in the review log"
    draft, refs = found
    entry = {"adr_id": adr_id, "verdict": verdict, "reviewer": reviewer, "at": now_iso(), "comment": comment,
             "draft": draft, "refs": refs}
    if verdict == "corrected":
        entry |= {"reason": reason, "alternatives": alternatives}
    append_review(log, entry)
    return None


def apply(cfg: RepoConfig, board: Board, adr_id: str, verdict: str, *, llm: str | None = None, export: bool = True,
          say: Any = None) -> dict[str, Any]:
    """Make the board and the export show the review log: first what needs no model, then the rest.

    ``say(result)`` is called after the first step with the state so far. Returns the final result."""
    out: dict[str, Any] = {"phase": "applied", "adr_id": adr_id, "verdict": verdict, "error": None, "runs": [],
                           "usage": {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}}
    try:
        thinkers = discover()
        gateway = build_gateway(llm)
        steps = [Runner(cfg, board, gateway=Deferred(gateway), thinkers=thinkers, only=set(FIRST_STEP),
                        log=lambda _line: None, use_recorded_frames=True),
                 Runner(cfg, board, gateway=gateway, thinkers=thinkers, only=affected(thinkers),
                        log=lambda _line: None, use_recorded_frames=True)]
    except (CatalogError, ModelUnavailable, FileNotFoundError) as err:
        return out | {"phase": "done", "error": str(err)}
    lines: list[dict[str, Any]] = []
    for step, runner in enumerate(steps):
        lines += runner.run()
        if export:
            export_board(cfg, board, runner.frames)
        out["runs"] = [{"thinker": line["thinker"], "frame": line["frame"], "status": line["status"]} for line in lines]
        for key in out["usage"]:
            out["usage"][key] = round(sum(line[key] for line in lines), 6)
        out["error"] = not_applied(board, adr_id, verdict, lines)
        if step == 0 and say is not None:
            say(dict(out))
    return out | {"phase": "done"}


def not_applied(board: Board, adr_id: str, verdict: str, lines: list[dict[str, Any]]) -> str | None:
    """Why the board does not show the verdict after the run, or None when it does.

    The line is in the log either way. A run that was skipped or refused (no model, the gate) leaves the
    decision as it was, and the next ``checky run`` tries again."""
    origins = {n.payload.get("origin") for n in board.notes("adr") if n.payload.get("adr_id") == adr_id}
    if verdict in ACCEPTING:
        applied = "confirmed" in origins
    elif verdict == "rejected":
        applied = not origins
    else:
        applied = "confirmed" not in origins
    if applied:
        return None
    last = [line for line in lines if line["thinker"] in ("feed.reviews", "adr.retro")]
    why = next((f"{line['thinker']} {line['status']}: {str(line['error']).splitlines()[0]}" for line in last
                if line.get("error")), None)
    if why is None:
        refused = [r["reason"] for run in board.runs() if run["thinker"] == "adr.retro" for r in run["rejected"]]
        why = f"adr.retro refused the decision: {refused[-1]}" if refused else "adr.retro did not run"
    return f"the verdict is in the review log, but the board does not show it yet. {why}"


def register(app: typer.Typer) -> None:
    @app.command("review")
    def review_command(
        repo: str = typer.Argument(..., help="Name of a file in config/repos, or a path to a YAML file."),
        adr_id: str = typer.Argument(..., help='Id of a derived decision, for example "derived-pr-123".'),
        verdict: str = typer.Option(..., help="confirmed | corrected | rejected | withdrawn"),
        reviewer: str = typer.Option(..., help="Who gives the verdict."),
        comment: str = typer.Option("", help="Why."),
        reason: str = typer.Option("", help="With corrected: the reason of the decision, in your words."),
        alternatives: str = typer.Option("", help="With corrected: the options that were considered."),
        as_json: bool = typer.Option(False, "--json", help="Print one JSON object and nothing else."),
        llm: str | None = typer.Option(None, help="off | fake | live. Default: live when a key is set, else off."),
        board: Path | None = typer.Option(None, help="Board file. Default: <data dir>/boards/<repo>.sqlite"),
        export: bool = typer.Option(True, help="Write results/<repo>/ again, so a reload shows the verdict."),
    ) -> None:
        """Confirm, correct or reject a derived decision. The thinkers that read decisions run again."""
        cfg = load_repo(repo)
        if verdict not in VERDICTS:
            raise typer.BadParameter(f"unknown verdict {verdict}, known: {', '.join(VERDICTS)}")
        if not reviewer.strip():
            raise typer.BadParameter("the reviewer has no name")
        if verdict == "corrected" and not (reason.strip() or alternatives.strip()):
            raise typer.BadParameter("a correction needs --reason or --alternatives")
        path = board or board_path(cfg.name)
        _require_analysis(cfg, path)

        def say(result: dict[str, Any]) -> None:
            if as_json:  # one object per line, flushed, so a caller reads each step when it happens
                typer.echo(json.dumps(result, ensure_ascii=False))

        # Recording needs no lock: it reads the board and appends one line to the log. So a verdict is
        # taken at once, also while an earlier one is still being applied.
        with closing(Board(path, read_only=True)) as reader:
            problem = record(cfg, reader, adr_id, verdict, " ".join(reviewer.split()), comment=comment.strip(),
                             reason=reason.strip(), alternatives=alternatives.strip())
        if problem:
            say({"phase": "recorded", "adr_id": adr_id, "verdict": verdict, "error": problem})
            if not as_json:
                typer.echo(f"Not recorded: {problem}")
            raise typer.Exit(1)
        say({"phase": "recorded", "adr_id": adr_id, "verdict": verdict, "error": None})
        with board_lock(path, lambda: typer.echo(f"Waiting for another command on {cfg.name}.", err=True)):
            with closing(Board(path)) as store:
                out = apply(cfg, store, adr_id, verdict, llm=llm, export=export, say=say)
        say(out)
        if not as_json:
            if out["error"]:
                typer.echo(f"Not applied: {out['error']}")
            else:
                ran = ", ".join(sorted({run["thinker"] for run in out["runs"]})) or "nothing"
                typer.echo(f"{reviewer} {verdict} {adr_id}. Ran again: {ran}.")
        if out["error"]:
            raise typer.Exit(1)
