"""``checky review <repo> <adr id>``: record what a human says about a derived decision, and apply it.

The dashboard calls this command with ``--json`` when a reviewer presses a button on a decision. The
command works in three steps, and says after each one where it stands, so a caller need not wait for the
slow part:

1. recorded: the verdict is one more line in the review log of the repository (``checky.reviews``). This
   needs no lock on the board, so it is done at once, also while another command works on the board.
2. applied: ``feed.reviews`` reads the log and ``adr.retro`` freezes or drops the decision, and the export
   is written. This step asks ``adr.retro`` nothing new (``adr_ask`` is off), so it calls no model and a
   reload shows the verdict after a moment.
3. done: the command has ended. By default nothing more ran: the thinkers that depend on decisions (rules,
   drift verdicts, judgments, topics) wait, and the export says how many decisions wait (``reviews`` in
   the manifest). They follow with ``checky apply-reviews <repo>``, with a ``checky run``, or with the
   next commit that ``checky watch`` sees. With CHECKY_REVIEW_APPLY=now they run in this step instead,
   which calls models and can take minutes. The follow-up, in either way, lets ``adr.retro`` ask the
occasions that are open: new drafts can show new problems (docs/adr/0270).

With ``--json`` each step prints one JSON object on a line of its own, with "phase". See docs/adr/0234
and 0270.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, MutableMapping
from contextlib import closing
from pathlib import Path
from typing import Any

import typer

from checky.board.gate import pack_refs
from checky.board.lock import board_lock
from checky.board.store import Board
from checky.commands.ask import _require_analysis
from checky.config import RepoConfig, board_path, load_repo
from checky.export import export_board, status_path
from checky.llm.gateway import ModelUnavailable, build_gateway
from checky.llm.usage import PROVIDERS
from checky.reviews import ACCEPTING, GROUNDS, VERDICTS, affected, append_review, read_reviews, waiting
from checky.runner.runner import CatalogError, Runner, discover, now_iso
from checky.runner.status import StatusFile

DRAFT_FIELDS = ("title", "context", "decision", "reason", "alternatives", "consequences", "date", "sources",
                "reason_sources", "model", "changepoint", "change", "kind", "kind_reason", "signals", "kind_unsure")
FIRST_STEP = ("feed.reviews", "adr.retro")  # what makes a verdict visible, without a model
# When the analysis behind the decisions follows a verdict (docs/adr/0270). "later": a verdict is recorded and
# shown, nothing more. The rest follows with ``checky apply-reviews`` or with the next regular run, and the
# decisions page says how many verdicts wait. "now": every verdict runs the rest at once, which can take
# minutes and calls models.
APPLY_MODES = ("later", "now")


def apply_mode(cfg: RepoConfig, env: Mapping[str, str] = os.environ) -> str:
    """CHECKY_REVIEW_APPLY, else the limit ``review_apply`` of the repo, else "later"."""
    mode = str(env.get("CHECKY_REVIEW_APPLY") or cfg.limit("review_apply", "later")).strip().lower()
    if mode not in APPLY_MODES:
        raise ValueError(f"CHECKY_REVIEW_APPLY and the limit review_apply are one of: {', '.join(APPLY_MODES)}, not {mode!r}")
    return mode


def own_budget(env: MutableMapping[str, str] = os.environ) -> None:
    """Let the verdicts count against a usage log and a budget per day of their own.

    The dashboard starts this command with the environment of the Ask page, so without these variables a
    verdict spends from the budget of the questions. CHECKY_REVIEW_USAGE_LOG names the log of the verdicts,
    CHECKY_REVIEW_BUDGET_ANTHROPIC_PER_DAY_USD and CHECKY_REVIEW_BUDGET_TYPESAFE_PER_DAY_USD their budget
    per provider and UTC day (docs/adr/0240). Each one replaces its general variable for this command."""
    if env.get("CHECKY_REVIEW_USAGE_LOG"):
        env["CHECKY_USAGE_LOG"] = env["CHECKY_REVIEW_USAGE_LOG"]
    for provider in PROVIDERS:
        own = env.get(f"CHECKY_REVIEW_BUDGET_{provider.upper()}_PER_DAY_USD")
        if own:
            env[f"CHECKY_BUDGET_{provider.upper()}_PER_DAY_USD"] = own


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
           reason: str = "", alternatives: str = "", ground: str = "") -> str | None:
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
    if verdict == "rejected" and ground:
        entry["ground"] = ground
    append_review(log, entry)
    return None


def apply(cfg: RepoConfig, board: Board, adr_id: str, verdict: str, *, llm: str | None = None, export: bool = True,
          say: Any = None) -> dict[str, Any]:
    """Make the board and the export show the review log: first what needs no model, then, in mode "now",
    the rest. In mode "later" the rest waits for ``follow`` or for the next regular run.

    ``say(result)`` is called after the first step with the state so far. Returns the final result."""
    # a reader follows the round only where the export is written too
    told = {"source": "review", "status": StatusFile(status_path(cfg.name)) if export else None}
    out: dict[str, Any] = {"phase": "applied", "adr_id": adr_id, "verdict": verdict, "error": None, "runs": [],
                           "usage": {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}}
    try:
        thinkers = discover()
        mode = apply_mode(cfg)
        gateway = build_gateway(llm)
        # The first step applies the verdict, nothing more: adr.retro keeps and freezes, and asks no occasion that
        # is open, so it calls no model and the page answers at once. The second step, the follow-up of mode
        # "now", may ask the open occasions: it runs in the background, and new drafts can show new problems.
        quick = cfg.model_copy(update={"limits": {**cfg.limits, "adr_ask": False}})
        steps = [Runner(quick, board, gateway=gateway, thinkers=thinkers, only=set(FIRST_STEP),
                        log=lambda _line: None, use_recorded_frames=True, **told),
                 Runner(cfg, board, gateway=gateway, thinkers=thinkers, only=affected(thinkers),
                        log=lambda _line: None, use_recorded_frames=True, **told)][: 2 if mode == "now" else 1]
    except (CatalogError, ModelUnavailable, FileNotFoundError, ValueError) as err:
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


def follow(cfg: RepoConfig, board: Board, *, llm: str | None = None, export: bool = True) -> dict[str, Any]:
    """Run everything behind the decisions for the verdicts that wait, and write the export.

    This is the step a verdict leaves out in mode "later". ``adr.retro`` may ask the occasions that are open, so
    this step can call models and cost money, within the budget of the reviews. Returns the runs, what they used, and what still waits afterwards."""
    # a reader follows the round only where the export is written too
    told = {"source": "review", "status": StatusFile(status_path(cfg.name)) if export else None}
    out: dict[str, Any] = {"phase": "done", "error": None, "runs": [],
                           "usage": {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}}
    try:
        thinkers = discover()
        runner = Runner(cfg, board, gateway=build_gateway(llm), thinkers=thinkers, only=affected(thinkers),
                        log=lambda _line: None, use_recorded_frames=True, **told)
    except (CatalogError, ModelUnavailable, FileNotFoundError) as err:
        return out | {"error": str(err), "reviews": waiting(board)}
    lines = runner.run()
    if export:
        export_board(cfg, board, runner.frames)
    out["runs"] = [{"thinker": line["thinker"], "frame": line["frame"], "status": line["status"]} for line in lines]
    for key in out["usage"]:
        out["usage"][key] = round(sum(line[key] for line in lines), 6)
    out["reviews"] = waiting(board)
    stopped = [line for line in lines if line["status"] != "done"]
    if stopped:
        first = stopped[0]
        out["error"] = (f"{first['thinker']} {first['status']}: {str(first.get('error') or '').splitlines()[0] if first.get('error') else 'see its run'}. "
                        "The verdicts still wait, and the next run tries again.")
    return out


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
        as_json: bool = typer.Option(False, "--json", help="Print one JSON object per step (recorded, applied, done), one per line, and nothing else."),
        llm: str | None = typer.Option(None, help="off | fake | live. Default: live when a key is set, else off."),
        board: Path | None = typer.Option(None, help="Board file. Default: <data dir>/boards/<repo>.sqlite"),
        export: bool = typer.Option(True, help="Write results/<repo>/ again, so a reload shows the verdict."),
    ) -> None:
        """Confirm, correct or reject a derived decision. The decision shows the verdict at once, the rest of
        the analysis follows with `checky apply-reviews` or the next run."""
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
        _require_analysis(cfg, path)
        try:
            apply_mode(cfg)  # a wrong setting stops the command before the verdict is recorded
        except ValueError as err:
            raise typer.BadParameter(str(err)) from err
        own_budget()  # in mode "now" the last step calls models

        def say(result: dict[str, Any]) -> None:
            if as_json:  # one object per line, flushed, so a caller reads each step when it happens
                typer.echo(json.dumps(result, ensure_ascii=False))

        # Recording needs no lock: it reads the board and appends one line to the log. So a verdict is
        # taken at once, also while an earlier one is still being applied.
        with closing(Board(path, read_only=True)) as reader:
            problem = record(cfg, reader, adr_id, verdict, " ".join(reviewer.split()), comment=comment.strip(),
                             reason=reason.strip(), alternatives=alternatives.strip(), ground=ground)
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

    @app.command("apply-reviews")
    def apply_reviews_command(
        repo: str = typer.Argument(..., help="Name of a file in config/repos, or a path to a YAML file."),
        as_json: bool = typer.Option(False, "--json", help="Print one JSON object and nothing else."),
        llm: str | None = typer.Option(None, help="off | fake | live. Default: live when a key is set, else off."),
        board: Path | None = typer.Option(None, help="Board file. Default: <data dir>/boards/<repo>.sqlite"),
        export: bool = typer.Option(True, help="Write results/<repo>/ again."),
    ) -> None:
        """Let the analysis follow the verdicts that wait: rules, drift verdicts, judgments and topics run
        again where a reviewed decision changed their input. A regular ``checky run`` does the same."""
        cfg = load_repo(repo)
        path = board or board_path(cfg.name)
        _require_analysis(cfg, path)
        own_budget()
        with board_lock(path, lambda: typer.echo(f"Waiting for another command on {cfg.name}.", err=True)):
            with closing(Board(path)) as store:
                out = follow(cfg, store, llm=llm, export=export)
        if as_json:
            typer.echo(json.dumps(out, ensure_ascii=False))
        elif out["error"]:
            typer.echo(f"Not finished: {out['error']}")
        else:
            ran = ", ".join(sorted({run["thinker"] for run in out["runs"]})) or "nothing"
            typer.echo(f"The analysis follows every verdict now. Ran again: {ran}.")
        if out["error"]:
            raise typer.Exit(1)
