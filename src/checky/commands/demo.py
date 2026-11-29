"""``checky demo-step <repo>`` and ``checky demo-reset <repo>``: a demo that steps through the real history.

The repo file of a demo names a local branch as ``default_ref`` and the real ref as ``demo_upstream``. A step moves
the branch one commit forward on the first-parent line of the upstream and runs one round, so a reader sees what a
new commit does: the head moves, the thinkers run, the pages change. A reset puts the branch some commits back. Both
work on real commits, and ``git fetch`` never moves a local branch (docs/adr/0312).
"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

import typer

from checky.commands.watch import cycle
from checky.config import RepoConfig, board_path, load_repo
from checky.export import status_path
from checky.llm.gateway import ModelUnavailable, build_gateway
from checky.runner.status import StatusFile

log = logging.getLogger("checky.demo")


def _git(cfg: RepoConfig, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cfg.repo_path()), *args], check=True, capture_output=True,
                          text=True, timeout=300).stdout.strip()


def _demo(cfg: RepoConfig) -> tuple[str, str]:
    """The demo branch and its upstream. Exits for a repo file that is no demo, or a clone without the branch."""
    if not cfg.demo_upstream:
        typer.echo(f"{cfg.name} is no demo: its repo file has no demo_upstream", err=True)
        raise typer.Exit(1)
    branch = cfg.default_ref
    try:
        _git(cfg, "rev-parse", "--verify", f"refs/heads/{branch}")
    except subprocess.CalledProcessError as err:
        typer.echo(f"the clone {cfg.repo_path()} has no branch {branch}. Create it with: "
                   f"git -C {cfg.repo_path()} branch {branch} {cfg.demo_upstream}~10", err=True)
        raise typer.Exit(1) from err
    return branch, cfg.demo_upstream


def _move(cfg: RepoConfig, branch: str, target: str, phase: str, results: Path | None) -> None:
    """Point the branch at the target, say so, and run one round without a fetch."""
    old = _git(cfg, "rev-parse", f"refs/heads/{branch}")
    StatusFile.load(status_path(cfg.name, results)).write(state="running", source="demo", phase=phase, detail=None,
                                                          current=None, events=[], error=None)
    _git(cfg, "branch", "-f", branch, target)
    subject = _git(cfg, "log", "-1", "--format=%h %s", target)
    typer.echo(f"{branch}: {old[:12]} -> {target[:12]} ({subject})")
    log.info("%s: demo %s moved from %s to %s: %s", cfg.name, branch, old[:12], target[:12], subject)


def _round(cfg: RepoConfig, llm: str | None, results: Path | None) -> None:
    try:
        gateway = build_gateway(llm)
    except ModelUnavailable as err:
        typer.echo(f"{err}. Run with --llm off or --llm fake.")
        raise typer.Exit(2) from err
    cycle(cfg, board_path(cfg.name), gateway, results=results, say=typer.echo, source="demo")


def register(app: typer.Typer) -> None:
    @app.command("demo-step")
    def demo_step(
        repo: str = typer.Argument(..., help="Name of a file in config/repos, or a path to a YAML file."),
        llm: str | None = typer.Option(None, help="off | fake | live. Default: live when a key is set, else off."),
        results: Path | None = typer.Option(None, help="Folder for the export. Default: ./results"),
    ) -> None:
        """Move the demo branch one commit forward on its upstream and run one round."""
        cfg = load_repo(repo)
        branch, upstream = _demo(cfg)
        ahead = _git(cfg, "rev-list", "--first-parent", "--reverse", f"refs/heads/{branch}..{upstream}").split()
        if not ahead:
            typer.echo(f"{branch} is at {upstream} already: reset the demo with checky demo-reset {repo}", err=True)
            raise typer.Exit(1)
        _move(cfg, branch, ahead[0], "moving the demo one commit forward", results)
        typer.echo(f"{len(ahead) - 1} more commits until {upstream}")
        _round(cfg, llm, results)

    @app.command("demo-reset")
    def demo_reset(
        repo: str = typer.Argument(..., help="Name of a file in config/repos, or a path to a YAML file."),
        behind: int = typer.Option(10, min=0, help="First-parent commits behind the upstream."),
        llm: str | None = typer.Option(None, help="off | fake | live. Default: live when a key is set, else off."),
        results: Path | None = typer.Option(None, help="Folder for the export. Default: ./results"),
    ) -> None:
        """Put the demo branch some commits behind its upstream and run one round."""
        cfg = load_repo(repo)
        branch, upstream = _demo(cfg)
        line = _git(cfg, "rev-list", "--first-parent", upstream).split()
        target = line[min(behind, len(line) - 1)]
        _move(cfg, branch, target, f"setting the demo {behind} commits back", results)
        _round(cfg, llm, results)
