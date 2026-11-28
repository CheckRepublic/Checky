"""``checky review <repo> <adr id>``: record what a human says about a derived decision, and apply it.

The dashboard calls this command with ``--json`` when a reviewer presses a button on a decision. The verdict
is one more line in the review log of the repository (``checky.reviews``). Then the thinkers that read
reviews or decisions run again, and the export is written, so a reload shows the result: ``feed.reviews``
reads the log, ``adr.retro`` freezes or drops the decision, and what depends on decisions follows (rules,
drift verdicts, topics). Those may call a model. See docs/adr/0234.
"""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
from typing import Any

import typer

from checky.board.gate import pack_refs
from checky.board.lock import board_lock, lock_path
from checky.board.model import Frame
from checky.board.store import Board
from checky.commands.ask import _require_analysis
from checky.config import RepoConfig, board_path, load_repo
from checky.export import export_board
from checky.llm.gateway import ModelUnavailable, build_gateway
from checky.reviews import ACCEPTING, GROUNDS, VERDICTS, append_review, read_reviews
from checky.runner.manifest import Thinker
from checky.runner.runner import CatalogError, Runner, discover, now_iso

DRAFT_FIELDS = ("title", "context", "decision", "reason", "alternatives", "consequences", "date", "sources",
                "reason_sources", "model", "changepoint", "change", "kind", "kind_reason", "signals", "kind_unsure")
SOURCE = "adr.review"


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


def review(cfg: RepoConfig, board: Board, adr_id: str, verdict: str, reviewer: str, *, comment: str = "",
           reason: str = "", alternatives: str = "", ground: str = "", llm: str | None = None) -> tuple[dict[str, Any], list[Frame]]:
    """Append the verdict to the log and run what depends on it. Returns (result, frames)."""
    out: dict[str, Any] = {"adr_id": adr_id, "verdict": verdict, "error": None, "runs": [],
                           "usage": {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}}
    log = cfg.reviews_path()
    found = draft_of(board, adr_id, read_reviews(log))
    if found is None:
        out["error"] = f"no derived decision {adr_id} on the board and none in the review log"
        return out, []
    try:
        thinkers = discover()
        # a verdict is applied, nothing more: adr.retro keeps and freezes, and asks no occasion that is open
        cfg = cfg.model_copy(update={"limits": {**cfg.limits, "adr_ask": False}})
        runner = Runner(cfg, board, gateway=build_gateway(llm), thinkers=thinkers, only=affected(thinkers),
                        log=lambda _line: None, use_recorded_frames=True)
    except (CatalogError, ModelUnavailable, FileNotFoundError) as err:
        out["error"] = str(err)
        return out, []
    draft, refs = found
    entry = {"adr_id": adr_id, "verdict": verdict, "reviewer": reviewer, "at": now_iso(), "comment": comment,
             "draft": draft, "refs": refs}
    if verdict == "corrected":
        entry |= {"reason": reason, "alternatives": alternatives}
    if verdict == "rejected" and ground:
        entry["ground"] = ground
    append_review(log, entry)
    lines = runner.run()
    out["runs"] = [{"thinker": line["thinker"], "frame": line["frame"], "status": line["status"]}
                   for line in lines]
    for key in out["usage"]:
        out["usage"][key] = round(sum(line[key] for line in lines), 6)
    out["error"] = not_applied(board, adr_id, verdict, lines)
    return out, runner.frames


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
        ground: str = typer.Option("", help="With rejected: not_architecture, when the choice is a feature or "
                                            "product decision."),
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
        if ground and (ground not in GROUNDS or verdict != "rejected"):
            raise typer.BadParameter(f"--ground goes with rejected and is one of: {', '.join(GROUNDS)}")
        if verdict == "corrected" and not (reason.strip() or alternatives.strip()):
            raise typer.BadParameter("a correction needs --reason or --alternatives")
        path = board or board_path(cfg.name)
        if not lock_path(path).is_file():
            _require_analysis(cfg, path)
        with board_lock(path, lambda: typer.echo(f"Waiting for another command on {cfg.name}.", err=True)):
            _require_analysis(cfg, path)
            with closing(Board(path)) as store:
                out, frames = review(cfg, store, adr_id, verdict, " ".join(reviewer.split()), comment=comment.strip(),
                                     reason=reason.strip(), alternatives=alternatives.strip(), ground=ground, llm=llm)
                if export and frames:
                    export_board(cfg, store, frames)
                if as_json:
                    typer.echo(json.dumps(out, ensure_ascii=False))
                elif out["error"]:
                    typer.echo(f"Not applied: {out['error']}")
                else:
                    ran = ", ".join(sorted({run["thinker"] for run in out["runs"]})) or "nothing"
                    typer.echo(f"{reviewer} {verdict} {adr_id}. Ran again: {ran}.")
                if out["error"]:
                    raise typer.Exit(1)
