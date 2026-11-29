"""Command line: ``checky run <repo>``, ``checky export <repo>``, ``checky catalog``, ``checky status <repo>``.

More commands register themselves from the package ``checky.commands``.
"""

from __future__ import annotations

import importlib
import json
import pkgutil
import signal
import sys
from contextlib import closing
from pathlib import Path

import typer

from checky import kinds, logs
from checky.board.doctor import check_board
from checky.board.lock import board_lock
from checky.board.store import Board
from checky.config import board_path, load_env, load_repo
from checky.export import catalogue, export_board, status_path
from checky.llm.gateway import ModelUnavailable, build_gateway
from checky.runner.runner import Runner, check_catalog, discover
from checky.runner.status import StatusFile

app = typer.Typer(add_completion=False, no_args_is_help=True, help="Checky: visualise and judge a codebase.")


def _stop(signum: int, _frame: object) -> None:
    """A stop by a signal ends like an interrupt: open requests write their line in the usage log."""
    sys.exit(128 + signum)


@app.callback()
def _main() -> None:
    load_env()
    logs.setup()
    # The dashboard stops a question that takes too long with SIGTERM, and `docker stop` stops the watcher with it.
    # Without a handler the process ends at once and its open reservation stays in the log (docs/adr/0244).
    signal.signal(signal.SIGTERM, _stop)


@app.command()
def run(
    repo: str = typer.Argument(..., help="Name of a file in config/repos, or a path to a YAML file."),
    board: Path | None = typer.Option(None, help="Board file. Default: <data dir>/boards/<repo>.sqlite"),
    max_stage: int = typer.Option(5, help="Run only thinkers up to this build stage."),
    only: str | None = typer.Option(None, help="Comma-separated thinker ids."),
    llm: str | None = typer.Option(None, help="off | fake | live. Default: live when a key is set, else off."),
    export: bool = typer.Option(True, help="Write results/<repo>/ after the run."),
    results: Path | None = typer.Option(None, help="Folder for the export. Default: ./results"),
) -> None:
    """Feed the board from the repo and run every thinker that has new input."""
    cfg = load_repo(repo)
    try:
        gateway = build_gateway(llm)
    except ModelUnavailable as err:
        typer.echo(f"{err}. Run with --llm off or --llm fake.")
        raise typer.Exit(2) from err
    typer.echo(f"models: {gateway.mode}")
    path = board or board_path(cfg.name)
    with board_lock(path, lambda: typer.echo(f"Waiting for another command on {cfg.name}.", err=True)), closing(Board(path)) as store:
        runner = Runner(cfg, store, gateway=gateway, max_stage=max_stage,
                        only=set(only.split(",")) if only else None, log=typer.echo,
                        status=StatusFile(status_path(cfg.name, results)))
        store.set_meta("repo", cfg.name)
        report = runner.run()
        failed = [r for r in report if r["status"] == "failed"]
        tokens_in = sum(r["input_tokens"] for r in report)
        tokens_out = sum(r["output_tokens"] for r in report)
        cost = sum(r["cost_usd"] for r in report)
        typer.echo(f"{len(report)} runs, {len(failed)} failed, tokens in {tokens_in} out {tokens_out}, cost {cost:.4f} USD")
        for line in check_board(store) if runner.changed else []:
            typer.echo(f"board check: {line}")
        if export:
            out = export_board(cfg, store, runner.frames, results)
            typer.echo(f"exported to {out}")
    if failed or not runner.settled:
        raise typer.Exit(1)


@app.command("export")
def export_cmd(repo: str, board: Path | None = None, results: Path | None = None) -> None:
    """Write results/<repo>/ from an existing board."""
    cfg = load_repo(repo)
    path = board or board_path(cfg.name)
    with board_lock(path, lambda: typer.echo(f"Waiting for another command on {cfg.name}.", err=True)), closing(Board(path)) as store:
        typer.echo(f"exported to {export_board(cfg, store, None, results)}")  # frames as the runs recorded them


@app.command()
def catalog(as_json: bool = typer.Option(False, "--json"),
            pipeline: bool = typer.Option(False, "--pipeline", help="As JSON, what the runs page draws the pipeline "
                                          "from: the thinkers, the names of the levels and the first inputs.")) -> None:
    """Print the thinkers in run order and check that the note kinds form no cycle."""
    order = check_catalog(discover(), strict=True)
    if pipeline:
        typer.echo(json.dumps(catalogue(order)))
        return
    rows = [
        {"id": t.id, "type": t.type, "level": t.level, "stage": t.stage, "frame": t.frame,
         "consumes": [c.kind + ("?" if c.optional else "") for c in t.consumes], "produces": list(t.produces),
         "model_use": t.model_use or None}
        for t in order
    ]
    if as_json:
        typer.echo(json.dumps(rows, indent=1))
        return
    for r in rows:
        typer.echo(f"{r['id']:22} {r['type']:14} E{r['level']} stage {r['stage']} {r['frame']:8} "
                   f"{', '.join(r['consumes']) or '-'} -> {', '.join(r['produces'])}")
    typer.echo(f"{len(rows)} thinkers, {len(kinds.all_kinds())} kinds, no cycle")


@app.command()
def status(repo: str, board: Path | None = None) -> None:
    """Counts of the current notes per kind and the cost so far."""
    cfg = load_repo(repo)
    store = Board(board or board_path(cfg.name))
    for kind, count in store.counts_by_kind().items():
        typer.echo(f"{kind:26} {count}")
    runs = store.runs(outputs=False)
    typer.echo(f"runs {len(runs)}, cost {sum(r['cost_usd'] for r in runs):.4f} USD")
    for run in store.outdated():
        # the board still shows what this thinker wrote before, for an input that is gone
        reason = (run["error"] or "").splitlines()[0:1]
        typer.echo(f"outdated: {run['thinker']} in {run['frame_key']}, its last attempt {run['status']}"
                   + (f" ({reason[0]})" if reason else ""))
    store.close()


def _register_commands() -> None:
    import checky.commands as package

    for info in sorted(pkgutil.iter_modules(package.__path__), key=lambda i: i.name):
        module = importlib.import_module(f"checky.commands.{info.name}")
        if hasattr(module, "register"):
            module.register(app)


_register_commands()

if __name__ == "__main__":
    app()
